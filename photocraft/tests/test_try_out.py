# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The tools' own tests (try_out): the picture and what counts as right, one test on an engine, when one may run, and how a job of
the person's own gets past it at any moment.

The engine is a server on 127.0.0.1 that answers as ComfyUI does and draws what a test tells it. The App, the setup and the service
are the real ones, in a throw-away folder."""

import io
import json
import random
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

import test_setup_run as world  # noqa: E402
import test_v53_pick_queue as picks  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from roodini_photocraft import engine_link, outcome, service, setup_run, try_out, wevisone  # noqa: E402
from roodini_photocraft import setup_words as w  # noqa: E402
from roodini_photocraft.bridge import PhotoCraftBridge  # noqa: E402

from roodini import catalog, downloads, engine_files, workflow  # noqa: E402
from roodini.backend import BackendUnavailable, GenerationCancelled  # noqa: E402
from roodini.comfy_api import ComfyApiError, ComfyClient  # noqa: E402
from roodini.server import EngineDidNotStart  # noqa: E402
from roodini.setup_plan import PART_OF  # noqa: E402
from roodini.setup_state import ENGINE  # noqa: E402

SMALL, PEOPLE, SELECT, CHANGE = world.ALL
CATALOG = catalog.load_merged(base=Path("does/not/exist"))
CAPS = workflow.Capabilities(inpaint_nodes=True, native_lama=True)
SECONDS = 10.0


def spec(model):
    return catalog.model_spec_for(catalog.by_id(CATALOG, model), CATALOG, None)


def png(im):
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def noise(size, strength, cell=1, seed=3):
    """Grey with noise: every pixel, or blotches of ``cell`` pixels as an unfinished picture has them."""
    rnd, n = random.Random(seed), size // cell
    bands = [Image.frombytes("L", (n, n), bytes(max(0, min(255, round(rnd.gauss(128, strength)))) for _ in range(n * n))) for _ in range(3)]
    return Image.merge("RGB", bands).resize((size, size), Image.Resampling.BICUBIC)


def over(im, grain):
    return ImageChops.add(im, grain, 1, -128)


def until(done, seconds=SECONDS):
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise AssertionError("it never came")
        time.sleep(0.005)


class Engine:
    """A ComfyUI of a few lines. ``draw[part]`` makes its picture from the Shot, or raises what the engine then tells; ``hold``: it
    works until this is set, or until it is interrupted by the prompt's own id."""

    def __init__(self, folder: Path):
        self.folder, self.lock, self.kind = folder, threading.Lock(), "cuda"
        self.version = "0.45.0"
        (folder / "main.py").parent.mkdir(parents=True, exist_ok=True)
        self.draw = {"small": lambda on: on.clean, "people": lambda on: on.clean, "select": lambda on: on.disc, "change": self.apple}
        self.jobs, self.graphs, self.done, self.stopped, self.deleted, self.bare = [], [], {}, [], [], 0
        self.running, self.waiting, self.hold, self.takes = None, [], None, {}
        self.nodes = {"INPAINT_ExpandMask", "RoodiniLamaNative", "WeVisOneDetect", "PreviewAny"}
        self.clips = ["wevisone_vl_2b_bf16.safetensors"]
        engine = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, body, status=200):
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                where = urlsplit(self.path)
                self.answer(*engine.get(where.path, {k: v[0] for k, v in parse_qs(where.query).items()}))

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                self.answer(*engine.post(self.path, body))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        if self.hold is not None:
            self.hold.set()
        self.server.shutdown()
        self.server.server_close()

    @staticmethod
    def apple(on):
        im = Image.new("RGB", on.clean.size, (236, 232, 226))
        ImageDraw.Draw(im).ellipse([150, 150, 380, 380], fill=(190, 25, 30))
        return im

    def get(self, path, asked):
        if path == "/system_stats":
            card = {"type": self.kind, "name": f"{self.kind}:0 Card" if self.kind != "cpu" else "cpu", "vram_total": 8 << 30}
            return ({"system": {"comfyui_version": self.version, "argv": [str(self.folder / "main.py")]}, "devices": [card]},)
        if path.startswith("/object_info/"):
            node = path.rpartition("/")[2]
            if node == "CLIPLoader":
                return ({node: {"input": {"required": {"clip_name": [self.clips]}}}},)
            return ({node: {}} if node in self.nodes else {},)
        if path == "/queue":
            with self.lock:
                return ({"queue_running": [[0, self.running, {}]] if self.running else [], "queue_pending": [[1, n, {}] for n in self.waiting]},)
        if path.startswith("/history/"):
            number = path.rpartition("/")[2]
            return ({number: self.done[number]} if number in self.done else {},)
        if path == "/view":
            return ((self.folder / asked["type"] / asked.get("subfolder", "") / asked["filename"]).read_bytes(),)
        return ({"error": "not here"}, 404)

    def post(self, path, body):
        if path == "/upload/image":
            head, _, rest = body.partition(b"\x89PNG")
            text = head.decode("utf-8", "replace")
            name = text.partition('filename="')[2].partition('"')[0]
            subfolder = text.partition('name="subfolder"\r\n\r\n')[2].partition("\r\n")[0]
            spot = self.folder / "temp" / subfolder / name
            spot.parent.mkdir(parents=True, exist_ok=True)
            spot.write_bytes(b"\x89PNG" + rest[:rest.rindex(b"\r\n--")])
            return ({"name": name, "subfolder": subfolder, "type": "temp"},)
        said = json.loads(body or b"{}")
        if path == "/prompt":
            with self.lock:
                number = f"p{len(self.jobs)}"
                self.jobs.append(number)
                self.graphs.append(said["prompt"])
                self.waiting.append(number)
            threading.Thread(target=self.work, args=(number, said["prompt"]), daemon=True).start()
            return ({"prompt_id": number},)
        if path == "/queue":
            self.deleted += said.get("delete", [])
        elif path == "/interrupt":
            self.stopped.append(said.get("prompt_id"))
            self.bare += "prompt_id" not in said
        return ({},)

    def work(self, number, graph):
        until(lambda: self.running is None)
        with self.lock:
            self.waiting.remove(number)
            self.running = number
        kinds = {node["class_type"] for node in graph.values()}
        part = next(p for node, p in (("INPAINT_LoadInpaintModel", "small"), ("UNETLoader", "people"), ("WeVisOneDetect", "select"),
                                      ("CheckpointLoaderSimple", "change")) if node in kinds)
        out, images, error = "5" if part == "select" else "save", [], ""
        try:
            time.sleep(self.takes.get(part, 0))
            while self.hold is not None and not self.hold.wait(0.005):
                if number in self.stopped:
                    raise RuntimeError("Interrupted")
            size = Image.open(self.source(graph)).width if part != "change" else graph["latent"]["inputs"]["width"]
            made = self.draw[part](try_out.shot(size))
            # Pictures go where Roodini wants them, previews of masks into the engine's own temporary folder.
            kind, sub = ("output", "roodini") if graph[out]["class_type"] == "SaveImage" else ("temp", "")
            for i, im in enumerate(made if isinstance(made, list) else [made]):
                name = f"{number}-{i}.png"
                spot = self.folder / kind / sub / name
                spot.parent.mkdir(parents=True, exist_ok=True)
                spot.write_bytes(im if isinstance(im, bytes) else png(im))
                images.append({"filename": name, "subfolder": sub, "type": kind})
        except Exception as err:  # noqa: BLE001 - the engine tells it
            error = f"{type(err).__name__}: {err}"
        status = {"status_str": "error", "messages": [["execution_error", {"exception_message": error}]]} if error else {"status_str": "success"}
        with self.lock:
            self.done[number] = {"status": status, "outputs": {out: {"images": images}}}
            self.running = None

    def source(self, graph):
        name = next(n["inputs"]["image"] for n in graph.values() if n["class_type"] == "LoadImage")
        return self.folder / "temp" / name.removesuffix(" [temp]")

    def left(self):
        """The files that lie in Roodini's folders of the engine."""
        return sorted(str(p.relative_to(self.folder)) for kind in engine_files.KINDS for p in (self.folder / kind / "roodini").rglob("*") if p.is_file())


class ThePicture(unittest.TestCase):
    """What counts as right. The numbers of sound engines were measured on real ones."""

    def test_every_sound_result_passes(self):
        for side in (256, 512, 720):
            on = try_out.shot(side)
            with self.subTest(side):
                self.assertTrue(try_out.gone(on.clean, on))
                self.assertTrue(try_out.gone(over(on.clean, noise(side, 5)), on), "as much grain as a camera leaves")
                pale = Image.blend(on.clean, on.picture, 0.12)  # four times as far away as the worst sound one was
                self.assertTrue(try_out.gone(pale, on))
                self.assertTrue(try_out.gone(on.clean.resize((side // 2, side // 2)), on))

    def test_black_untouched_and_noisy_ones_fail(self):
        for side in (256, 512, 720):
            on = try_out.shot(side)
            bad = {"untouched": on.picture, "half gone": Image.blend(on.clean, on.picture, 0.5), **{c: Image.new("RGB", on.clean.size, c) for c in ("black", "white", "gray")},
                   **{f"noise {n}": over(on.clean, noise(side, n)) for n in (15, 30, 60)},
                   **{f"blotches {n}": over(on.clean, noise(side, n, 8)) for n in (20, 40, 60)}, "only noise": noise(side, 74)}
            for name, im in bad.items():
                with self.subTest(f"{name}, {side}"):
                    self.assertFalse(try_out.gone(im, on))

    def test_what_four_steps_left_would_not_pass(self):
        """An orange disc in place of the red one: a real result, as a colour."""
        on = try_out.shot(512)
        left = on.clean.copy()
        ImageDraw.Draw(left).ellipse([192, 192, 320, 320], fill=(186, 122, 84))
        self.assertFalse(try_out.gone(left, on))

    def test_select(self):
        on = try_out.shot(512)
        near = Image.new("L", on.disc.size)
        ImageDraw.Draw(near).ellipse([198, 198, 314, 314], fill=255)
        self.assertTrue(try_out.found(on.disc, on))
        self.assertTrue(try_out.found(near, on))
        everything, nothing = Image.new("L", on.disc.size, 255), Image.new("L", on.disc.size)
        beside = ImageChops.offset(on.disc, 90, 0)
        for wrong in (everything, nothing, beside, noise(512, 60).convert("L")):
            self.assertFalse(try_out.found(wrong, on))

    def test_a_painted_picture(self):
        with Image.open(ROOT / "photocraft" / "roodini_photocraft" / "samples" / "beach-walk.jpg") as photo:
            self.assertTrue(try_out.painted(photo))
        self.assertTrue(try_out.painted(Engine.apple(try_out.shot(512))))
        for wrong in (Image.new("RGB", (512, 512)), Image.new("RGB", (512, 512), (128, 120, 110)), noise(512, 74), noise(512, 40, 8), noise(512, 60, 8)):
            self.assertFalse(try_out.painted(wrong))

    def test_a_job_of_the_persons_own(self):
        """An empty picture proves nothing. A large removal takes longer than a usual one, a tiny one says nothing about that."""
        def result(im):
            return SimpleNamespace(images=[png(im)])

        self.assertEqual(try_out.worth(result(Image.new("RGB", (64, 64))), 3.0), 0.0)
        photo = Engine.apple(try_out.shot(1440))
        self.assertAlmostEqual(try_out.worth(result(photo), 20.0), 5.0)
        self.assertAlmostEqual(try_out.worth(result(photo.resize((300, 300))), 2.0), 2.0)
        self.assertAlmostEqual(try_out.worth(result(photo.resize((720, 720))), 25.0), 25.0)
        self.assertAlmostEqual(try_out.worth(result(photo.resize((720, 720))), 25.0, slow=False), setup_run.SLOW)  # it read the part too


class TheGraphs(unittest.TestCase):
    """Roodini's own builders take the four jobs."""

    def test_the_three_that_make_a_picture(self):
        for model, node in ((SMALL, "RoodiniLamaNative"), (PEOPLE, "UNETLoader")):
            on = try_out.shot(try_out.SIDE[PART_OF[model]])
            request = try_out.erasing(spec(model), on)
            graph = workflow.build_fill(request, "a.png", "b.png", request.sampling.seed, CAPS)
            self.assertIn(node, {n["class_type"] for n in graph.values()})
            self.assertEqual((request.width, request.height), on.picture.size)
        graph = workflow.build_txt2img(try_out.painting(spec(CHANGE)), 7)
        self.assertEqual(graph["latent"]["inputs"]["width"], 512)
        self.assertEqual(workflow.total_steps(graph), try_out.STEPS)

    def test_the_large_removal_gets_enough_steps(self):
        """With 4 steps a sound engine left an orange disc, with 8 it took it away."""
        self.assertGreaterEqual(try_out.erasing(spec(PEOPLE), try_out.shot(512)).sampling.steps, 8)

    def test_select_asks_as_a_click_does(self):
        graph = wevisone.workflow("wevisone_vl_2b_bf16.safetensors", "a.png", wevisone.DEFAULT_QUERY)
        self.assertEqual(graph["3"]["class_type"], "WeVisOneDetect")


class OnAnEngine(unittest.TestCase):
    """``run``: one job, on an engine that answers."""

    def setUp(self):
        folder = world.tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engine = Engine(self.root / "engine")
        self.addCleanup(self.engine.close)
        ensure = Mock(return_value=self.engine.url)
        self.app = SimpleNamespace(server=SimpleNamespace(ensure_running=ensure), catalog=CATALOG, models_root=self.root / "models", log=Mock(),
                                   paths=SimpleNamespace(base=self.root))
        quicker(self)

    def run_it(self, model, cancel=lambda: False, **more):
        return try_out.run(model, self.app, cancel, **more)

    def test_every_part_of_a_sound_engine_works(self):
        for model in world.ALL:
            found = self.run_it(model)
            self.assertEqual((found["ok"], found["why"]), (True, ""), model)
            self.assertGreater(found["seconds"], 0)
        self.assertEqual(len(self.engine.jobs), 4)

    def test_what_goes_wrong_has_its_reason(self):
        def fails(text):
            def draw(_on):
                raise RuntimeError(text)

            return draw

        draw = self.engine.draw
        for model, part in ((SMALL, "small"), (PEOPLE, "people"), (CHANGE, "change")):
            untouched = (lambda _on: noise(512, 60)) if part == "change" else lambda on: on.picture
            for made, why in ((lambda on: Image.new("RGB", on.clean.size), "wrong"), (untouched, "wrong"),
                              (lambda on: noise(on.clean.width, 70), "wrong"), (lambda _on: [], "empty"), (lambda _on: b"no picture at all", "empty"),
                              (fails("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB"), "memory"),
                              (fails("CUDA error: no kernel image is available for execution on the device"), "empty"), (fails("odd"), "empty")):
                with self.subTest(model=model, why=why), patch.dict(draw, {part: made}):
                    self.assertEqual({k: self.run_it(model)[k] for k in ("ok", "why")}, {"ok": False, "why": why})
        for made, why in ((lambda on: on.mask.point(lambda _v: 255), "wrong"), (lambda on: Image.new("L", on.disc.size), "wrong"),
                          (fails("Allocation on device 0 would exceed allowed memory. (out of memory)"), "memory"), (fails("odd"), "empty")):
            with self.subTest(model=SELECT, why=why), patch.dict(draw, {"select": made}):
                self.assertEqual(self.run_it(SELECT)["why"], why)

    def test_an_engine_that_lacks_what_a_part_needs(self):
        self.engine.nodes.clear()
        self.assertEqual(self.run_it(SMALL)["why"], "empty")
        self.engine.clips.clear()
        self.assertEqual(self.run_it(SELECT)["why"], "empty")

    def test_one_that_stops_in_the_middle(self):
        self.engine.hold = threading.Event()
        found = {}
        with patch.object(ComfyClient, "HISTORY_GRACE_S", 0.2):
            thread = threading.Thread(target=lambda: found.update(self.run_it(SMALL)))
            thread.start()
            until(lambda: self.engine.running)
            self.engine.close()
            thread.join(SECONDS)
        self.assertEqual(found.get("why"), "empty")

    def test_no_engine_says_nothing_about_a_part(self):
        for err in (EngineDidNotStart("no", "card"), BackendUnavailable("ComfyUI is not running")):
            self.app.server.ensure_running.side_effect = err
            with self.assertRaises(type(err)):
                self.run_it(SMALL)

    def test_it_ends_after_ten_minutes(self):
        self.engine.hold = threading.Event()
        with patch.object(try_out, "LONGEST", 0.3):
            self.assertEqual(self.run_it(SMALL)["why"], "time")
            self.assertEqual(self.run_it(SELECT)["why"], "time")
        self.assertEqual(self.engine.bare, 0, "only its own job is stopped")

    def test_select_gives_up_sooner_and_says_the_same(self):
        with patch.object(ComfyClient, "wait_for", side_effect=ComfyApiError("timed out waiting for the backend")):
            self.assertEqual(self.run_it(SELECT)["why"], "time")

    def test_a_cancel_is_no_answer(self):
        self.engine.hold, stop = threading.Event(), threading.Event()
        for model in world.ALL:
            stop.clear()
            threading.Timer(0.1, stop.set).start()
            with self.assertRaises(GenerationCancelled):
                self.run_it(model, stop.is_set)
            number = self.engine.jobs[-1]
            until(lambda number=number: number in self.engine.done)
            self.assertIn(number, self.engine.stopped, "it is stopped in the engine, by its own id")
        self.assertEqual(self.engine.bare, 0)

    def test_the_processor_gets_a_removal_of_the_usual_size(self):
        self.engine.kind = "cpu"
        self.assertTrue(self.run_it(SMALL)["ok"])
        self.assertEqual(self.engine.graphs[-1]["remove"]["class_type"], "RoodiniLamaNative")
        with Image.open(self.engine.source(self.engine.graphs[-1])) as sent:
            self.assertEqual(sent.width, 720)

    def test_reading_the_part_from_the_drive_is_no_part_of_its_time(self):
        """Only where the first one took long: the second one says how long each removal takes."""
        self.engine.takes["small"] = 0.4
        with patch.object(try_out, "SLOW", 0.3):
            def quick_from_now_on(on):
                self.engine.takes.clear()
                return on.clean

            self.engine.draw["small"] = quick_from_now_on
            found = self.run_it(SMALL)
        self.assertEqual((len(self.engine.jobs), found["ok"]), (2, True))
        self.assertLess(found["seconds"], 0.4)
        seeds = [graph["remove"]["inputs"]["seed"] for graph in self.engine.graphs]
        self.assertNotEqual(*seeds, "the engine would hand back the first one's picture")

    def test_it_uses_this_engine_and_no_other(self):
        """A profile can name an engine of its own for Select, which is another one."""
        (self.root / "selection-engine.json").write_text('{"port": 1}')
        self.app.selection_helper = True
        self.assertTrue(self.run_it(SELECT)["ok"])


def quicker(test):
    """The same waits, only shorter: an engine is asked every few milliseconds for its answer."""
    wait = ComfyClient.wait_for
    patcher = patch.object(ComfyClient, "wait_for", lambda self, *args, **k: wait(self, *args, **{"poll_interval": 0.01, **k}))
    patcher.start()
    test.addCleanup(patcher.stop)


class Evening(world.Windows):
    """The real App, setup and service of a computer with an 8 GB card, on which everything has just arrived."""

    def setUp(self):
        super().setUp()
        quicker(self)
        self.patch(patch.object(catalog, "load_merged", lambda *_a, _real=self.app.catalog, **_k: list(_real)))
        self.ai = Engine(self.root / "engine")
        self.addCleanup(self.ai.close)
        self.up, self.starts, self.start_fails = False, 0, None
        server = self.app.server
        server.url, server.is_healthy, server.start = lambda: self.ai.url, lambda _url=None: self.up, self.start
        server.touch = Mock()
        server.request_stop = Mock(side_effect=self.stop)
        self.pc, self.app.io.GimpProgress = Mock(), Mock()
        self.pc.call.return_value = {"session": {}, "document": {}}
        self.patch(patch.object(service, "App", lambda **_k: self.app))
        self.svc = service.Service(self.pc, PhotoCraftBridge(self.pc, self.root / "exchange", self.profile))
        self.shown = {"documentKey": "a", "view": {"zoom": 1}, "stamp": 1}
        self.svc.watcher = SimpleNamespace(snapshot=lambda: dict(self.shown))
        self.setup, self.tester = self.svc.setup, self.svc.tester
        self.tester._since -= 3600  # nobody has touched the picture for an hour
        self.tester._shown = repr(list(self.shown.values()))
        self.addCleanup(self.setup.leave)
        self.addCleanup(self.tester.end)

    def start(self, _progress=None, _cancel=None):
        self.starts += 1
        if self.start_fails is not None:
            raise self.start_fails
        self.up = True
        return self.ai.url

    def stop(self):
        was, self.up = self.up, False
        return was

    def wanted(self, *models, way="here", **more):
        """"Set it up" was pressed and all of it has come."""
        self.everything(*models)
        wish = world.Wish(made=time.time() - 600, way=way, engine_dir=str(self.place) if way == "here" else "", build="nvidia" if way == "here" else "",
                          models=list(models or world.ALL), lesson=dict.fromkeys(("sky", "person", "own"), "done"), once=list(PART_OF.values()), **more)
        wish.save(self.base)
        self.app.settings.comfy_dir = str(self.comfy)
        self.setup.wish = wish
        self.assertTrue(self.setup.start(0))
        self.key(self.setup)

    def looks(self, n=40):
        """The tester's looks, one after the other, until nothing is left to try."""
        for _ in range(n):
            pause = self.tester.look()
            if self.svc._warm is not None:
                self.svc._warm.join(SECONDS)
            self.assertTrue(self.setup.settle())
            if pause == try_out.RESTING and not self.setup.untested():
                return
        raise AssertionError((self.setup.untested(), self.proven()))

    def proven(self):
        return {m: p["ok"] or p["why"] for m, p in self.setup.wish.proven.items() if m != ENGINE}

    def parts(self):
        """The parts the engine was asked for, in their order."""
        nodes = (("INPAINT_LoadInpaintModel", "small"), ("UNETLoader", "people"), ("WeVisOneDetect", "select"), ("CheckpointLoaderSimple", "change"))
        return [next(p for node, p in nodes if any(n["class_type"] == node for n in graph.values())) for graph in self.ai.graphs]

    def her_job(self):
        """As Service._start does it: the job runs, then the tester hears of it. Returns what ends the job."""
        over = threading.Event()
        self.svc._thread = threading.Thread(target=over.wait, args=(SECONDS,), daemon=True)
        self.svc._thread.start()
        self.tester.give_way()

        def end():
            over.set()
            self.svc._thread.join(SECONDS)

        self.addCleanup(end)
        return end

    def beside(self):
        """One look on another thread, as the tester makes it."""
        thread = threading.Thread(target=self.tester.look, daemon=True)
        thread.start()
        self.addCleanup(thread.join, SECONDS)
        return thread


class TheTester(Evening):
    def test_everything_that_has_come_is_tried_once_and_nobody_notices(self):
        self.wanted()
        before = self.svc.state.snapshot()
        self.looks()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL, True))
        self.assertEqual((self.parts(), self.starts), (["small", "people", "select", "change"], 1))
        self.assertEqual(self.ai.left(), [], "nothing stays in the engine's folders")
        self.assertEqual(self.svc.state.snapshot(), before, "no job was ever shown")
        self.assertEqual((self.svc.layers, self.svc.busy(), getattr(self.app, "_active_backend", None) is None), ([], False, False))
        self.assertFalse(any(c.args and c.args[0] != "ui.inspect" for c in self.pc.call.call_args_list), "PhotoCraft hears nothing")
        self.pc.run.assert_not_called()

    def test_it_says_that_it_is_at_work(self):
        """An update does not wait for a test, but for whatever else the engine works on (Service.engine_has_work)."""
        self.wanted()
        seen, once = [self.tester.at_work()], self.tester._once
        with patch.object(self.tester, "_once", side_effect=lambda *a: seen.append(self.tester.at_work()) or once(*a)):
            self.looks()
        self.assertEqual((seen, self.tester.at_work()), ([False, *[True] * 4], False))

    def test_afterwards_the_engine_is_left_alone(self):
        """Only the start of a test counts as use: the engine's idle time ends it as after any job."""
        self.wanted()
        self.looks()
        used, asked = self.app.server.touch.call_count, len(self.ai.jobs)
        self.up = False  # it has stopped by itself
        for _ in range(5):
            self.assertEqual(self.tester.look(), try_out.RESTING)
        self.assertEqual((self.app.server.touch.call_count, len(self.ai.jobs), self.starts), (used, asked, 1))

    def test_small_removals_come_at_once_and_the_rest_when_nobody_works(self):
        self.wanted()
        self.up = True
        self.shown["stamp"] = 2  # something was chosen in a menu this very moment
        self.tester.look()
        self.assertEqual(self.parts(), ["small"])
        for key, value in (("stamp", 3), ("documentKey", "b"), ("view", {"zoom": 2})):
            self.shown[key] = value
            self.tester._since -= 19.0  # as if that had been 19 seconds ago
            self.tester.look()
            self.assertEqual(self.parts(), ["small"], key)
        self.tester._since -= 18.0
        self.tester.look()
        self.assertEqual(self.parts(), ["small"])
        self.tester._since -= 2.1
        self.tester.look()
        self.assertEqual(self.parts(), ["small", "people"])
        self.svc.layers = [object()]  # results wait for her word
        self.assertEqual(self.tester.look(), try_out.NEXT)
        self.assertEqual(self.parts(), ["small", "people"])
        self.svc.layers = []
        self.svc.hands_on = time.monotonic() - 19.0  # she writes what is to be painted, and is about to run it
        self.tester.look()
        self.assertEqual(self.parts(), ["small", "people"])
        self.svc.hands_on -= 1.1
        self.tester.look()
        self.assertEqual(self.parts(), ["small", "people", "select"])

    def test_not_while_she_works(self):
        self.wanted()
        end = self.her_job()
        self.assertEqual(self.tester.look(), try_out.NEXT)
        self.assertEqual((self.starts, self.ai.jobs), (0, []), "not even the engine is started for it")
        end()
        self.looks()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL, True))

    def test_not_while_the_engine_does_something_else(self):
        """A question of Select's light, or a job of GIMP's Roodini."""
        self.wanted()
        self.up, self.ai.running = True, "theirs"
        self.tester.look()
        self.assertEqual(self.ai.jobs, [])
        self.ai.running = None
        self.tester.look()
        self.assertEqual(self.parts(), ["small"])

    def test_her_own_job_ends_a_test_at_once(self):
        self.wanted()
        self.up, self.ai.hold, stopped = True, threading.Event(), set()
        for part in ("small", "people", "select"):
            thread = self.beside()
            until(lambda: self.ai.running)
            number, began = self.ai.running, time.monotonic()
            end = self.her_job()
            until(lambda number=number: number in self.ai.stopped)
            self.assertLess(time.monotonic() - began, 1.0)
            thread.join(SECONDS)
            self.assertFalse(thread.is_alive())
            self.assertEqual((self.ai.bare, set(self.ai.stopped) - {number}), (0, stopped), "only the test's own prompt")
            stopped.add(number)
            self.assertIn(part, self.parts())
            self.assertNotIn(world.ALL[("small", "people", "select").index(part)], self.setup.wish.proven, "it comes later, and says nothing now")
            end()
            until(lambda: self.ai.running is None)
            self.ai.hold.set()
            self.tester.look()
            self.assertTrue(self.setup.settle())
            self.ai.hold = threading.Event()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL[:3], True))

    def test_the_light_of_select_does_not_wait_for_a_test(self):
        """Somebody points at a new picture with Select, and nothing would light up until the test is over."""
        self.wanted(PEOPLE)
        self.up, self.ai.hold = True, threading.Event()
        thread = self.beside()
        until(lambda: self.ai.running)
        model, source = self.svc.selection.model, object()
        with (patch.object(self.svc, "glance", return_value=(None, False)), patch.object(self.svc, "_picture", return_value=(source, None)),
              patch.object(model, "ready"), patch.object(model, "objects", return_value=[])):
            self.svc.things(lambda: False)
        thread.join(SECONDS)
        self.assertFalse(thread.is_alive())
        self.assertEqual((set(self.ai.stopped), self.proven()), (set(self.ai.jobs), {}))
        self.ai.hold = None
        self.tester.look()
        self.assertEqual(len(self.ai.jobs), 1, "nor does the next test begin right behind it")

    def test_in_the_very_second_in_which_a_test_begins(self):
        """Whatever the order of the two: once her job runs, no test goes on, and none is taken for a failure."""
        self.wanted(SMALL)
        self.up, self.ai.hold = True, threading.Event()
        rnd = random.Random(11)
        for turn in range(60):
            thread = self.beside()
            time.sleep(rnd.choice((0, 0, 0.001, 0.003, 0.01, 0.03)))
            end = self.her_job()
            thread.join(3.0)
            self.assertFalse(thread.is_alive(), turn)
            until(lambda: self.ai.running is None and not self.ai.waiting)
            end()
        self.assertEqual(self.proven(), {})
        self.assertEqual(self.ai.bare, 0)
        self.assertIsNone(self.tester._stop)
        self.ai.hold = None
        self.looks()
        self.assertEqual(self.proven(), {SMALL: True})

    def test_her_job_never_loses_the_engine(self):
        """A test has failed, and the engine is to be started again, in the moment in which she begins something: either her job runs on
        and the engine stays, or it waits for the one that starts."""
        self.wanted(SMALL)
        self.ai.draw["small"], self.up = lambda on: on.picture, True
        using, ending, lost, rnd, waited = threading.Event(), threading.Event(), [], random.Random(5), 0

        def pick(*_args):
            if not self.up:
                self.start()
            using.set()
            time.sleep(0.004)
            using.clear()
            return "Object selected."

        def stop():
            ending.set()
            if using.is_set():
                lost.append(1)
            self.up = False
            time.sleep(0.002)
            return True

        self.app.server.request_stop = stop
        self.svc.show_setup = Mock()
        with patch.object(self.svc.selection, "run", pick), patch.object(self.setup, "tried", Mock()):
            for _ in range(60):
                self.tester._failed.clear()
                self.tester._anew = True
                ending.clear()
                thread = self.beside()
                pause = rnd.choice((0, 0.0005, 0.001, 0.002, 0.004, 0.008, 0.016, None))
                if pause is None:  # right behind the end of the engine, however long this computer takes to get there
                    ending.wait(1)
                else:
                    time.sleep(pause)
                self.svc._run("select", {"action": "click"})
                waited += self.svc.renewing
                self.svc._thread.join(SECONDS)
                thread.join(SECONDS)
                if self.svc._warm is not None:
                    self.svc._warm.join(SECONDS)
                self.assertEqual(self.svc.state.state, "done")
        self.assertEqual(lost, [])
        self.assertGreater(waited, 0, "both ways were met")
        self.assertLess(waited, 60)

    def test_wrong_twice_is_an_answer(self):
        """The engine is started again in between, and one tool that fails does not hold up the others."""
        self.wanted()
        self.ai.draw["people"] = lambda on: Image.new("RGB", on.clean.size)
        self.looks()
        self.assertEqual(self.proven(), {**dict.fromkeys(world.ALL, True), PEOPLE: "wrong"})
        self.assertEqual((self.parts(), self.starts), (["small", "people", "people", "select", "change"], 2))
        self.app.server.request_stop.assert_called_once_with()
        self.looks()
        self.assertEqual(self.parts().count("people"), 2, "it is not tried for ever")

    def test_wrong_once_is_none(self):
        self.wanted(SMALL)
        answers = [lambda on: on.picture, lambda on: on.clean]
        self.ai.draw["small"] = lambda on: answers.pop(0)(on)
        self.looks()
        self.assertEqual((self.proven(), self.starts), ({SMALL: True}, 2))

    def test_an_engine_that_does_not_start_is_no_fault_of_a_tool(self):
        """The setup looks into it: the engine is tested once more. Nobody starts it again and again meanwhile, nor right afterwards."""
        self.wanted()
        self.start_fails = EngineDidNotStart("ComfyUI did not start at ... Last lines: ...", "crash", "0xC0000005")
        self.tester.look()
        self.svc._warm.join(SECONDS)
        self.key(self.setup)
        self.assertEqual((self.starts, self.light()), (1, "setting up · 95%"))
        self.assertEqual(self.queued(), [ENGINE])
        self.assertEqual(self.setup.untested(), [], "nothing can be tried on an engine that is tested itself")
        self.assertEqual(self.tester.look(), try_out.NEXT)
        self.engine_again()
        for _ in range(5):
            self.tester.look()
        self.assertEqual((self.starts, self.proven(), self.light()), (1, {}, "ready"), "it has just proven itself: nothing is amiss any more")
        self.start_fails, self.tester._start_at = None, 0.0  # a minute later
        self.looks()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL, True))

    def light(self):
        """The second line of the Computer bar for Remove, whose model is here."""
        facts = {"comfy_ok": True, "rows": [], "models": {"remove": [(SMALL, "LaMa")]}}
        return engine_link.tool_state(self.svc, "remove", facts).words

    def test_a_failure_without_a_setup_is_over_when_a_job_has_worked(self):
        """An artist who came before the setup: the engine did not start with PhotoCraft, but did for the first job."""
        self.everything()
        self.app.settings.comfy_dir = str(self.comfy)
        self.start_fails = EngineDidNotStart("ComfyUI did not start at ...", "port")
        self.svc.start_engine()
        self.svc._warm.join(SECONDS)
        self.assertEqual(self.light(), "not answering")
        self.svc._model_worked("LaMa", 1.0, SimpleNamespace(images=[]))
        self.assertEqual(self.light(), "ready")

    def test_start_is_pressed_where_nothing_starts_it(self):
        """The setting says that Roodini does not start it. Start counts for this session, Stop ends it, and the bars hear of both ends."""
        self.wanted()
        self.app.settings.autostart = False
        heard = self.svc.on_engine = Mock()
        self.assertFalse(self.svc.starts_engine())
        self.svc.start_engine(asked=True)
        self.svc._warm.join(SECONDS)
        self.assertEqual((self.starts, self.svc.engine, self.svc.starts_engine(), self.app.settings.autostart), (1, "ready", True, False))
        heard.assert_called_once_with()
        self.assertLessEqual(self.svc.engine_since, time.monotonic())
        self.assertGreater(self.svc.engine_since, 0.0)
        self.svc.stop_engine()
        self.assertFalse(self.svc.starts_engine())

    def test_what_stop_answers(self):
        """"Asked the AI backend (pid 68496) to shut down." read somebody who had pressed Stop the AI engine."""
        self.wanted()
        server = self.app.server
        for runs, asked, autostart, said in (({"server_pid": 68496}, True, False, service.STOPPED), ({}, False, False, service.STOPPED),
                                             ({"server_pid": 68496}, True, True, service.STOPPED + service.COMES_BACK), ({"server_pid": 68496}, False, True, service.NOT_STOPPED)):
            with self.subTest(runs=runs, asked=asked, autostart=autostart), patch.object(server, "read_state", return_value=runs), \
                    patch.object(server, "request_stop", return_value=asked):
                self.app.settings.autostart = autostart
                self.assertEqual(self.svc.stop_engine(), said)

    def test_an_engine_that_is_stopped_while_it_starts(self):
        """Whoever waits for it would take its end for a mishap, and start it once more (server.ServerManager._start_own)."""
        self.wanted()
        waits = threading.Event()

        def start(_progress, cancel):
            waits.set()
            until(cancel)
            raise GenerationCancelled("cancelled while the AI backend was starting")

        self.app.server.start = start
        self.app.server.request_stop = Mock(side_effect=[False, True])  # what looks after the engine is just about to come
        self.svc.start_engine()
        self.assertTrue(waits.wait(SECONDS))
        self.assertEqual(self.svc.stop_engine(), service.STOPS_SOON)
        self.svc._warm.join(SECONDS)
        self.key(self.setup)
        self.assertEqual((self.app.server.request_stop.call_count, self.light(), self.queued()), (2, "ready", []))
        self.app.server.start = lambda progress, cancel: start(progress, cancel) if cancel() else self.start()
        self.tester.look()
        self.assertEqual(self.starts, 0)
        self.assertTrue(self.svc.start_engine())  # Check, or a job of her own
        self.svc._warm.join(SECONDS)
        self.assertEqual((self.starts, self.light()), (1, "ready"))

    def test_a_stop_never_ends_the_start_of_her_next_job(self):
        """What is to be stopped has gone by itself already, and she presses Remove."""
        self.wanted()
        self.app.server.start = Mock(side_effect=GenerationCancelled("cancelled while the AI backend was starting"))
        asked = self.app.server.request_stop = Mock(return_value=False)
        self.svc.start_engine()
        until(lambda: asked.called)
        self.her_job()
        self.svc._warm.join(SECONDS)
        self.assertFalse(self.svc._warm.is_alive())
        times = asked.call_count
        time.sleep(0.5)
        self.assertEqual(asked.call_count, times)

    def test_a_start_that_goes_wrong_in_an_unknown_way_is_over_too(self):
        """Else the light would say "starting" for good, and nothing would ever be tried."""
        self.wanted()
        self.start_fails = EngineDidNotStart("ComfyUI did not start at ...", "crash")
        with patch.object(self.svc, "_setup_looks_into_it", side_effect=OSError("the drive is full")), patch.object(threading, "excepthook") as told:
            self.svc.start_engine()
            self.svc._warm.join(SECONDS)
        self.assertEqual((self.svc.engine, self.svc.renewing, told.call_count), ("", False, 1))

    def test_an_engine_that_comes_when_nobody_waits_for_it_any_more(self):
        """On a slow computer it takes longer than anybody waits, and works all the same."""
        self.wanted(SMALL)
        self.start_fails = BackendUnavailable("ComfyUI did not start at ... (gave up after 900 s)")
        self.tester.look()
        self.svc._warm.join(SECONDS)
        self.assertEqual(self.light(), "not answering")
        self.up = True
        self.looks()
        self.assertEqual((self.light(), self.proven()), ("ready", {SMALL: True}))

    def test_nothing_is_tried_on_an_engine_that_is_taken_off(self):
        """It would be started, and hold the files that are to go."""
        self.wanted()
        self.assertTrue(self.setup.untested())
        self.setup._removing = True
        self.assertEqual(self.setup.untested(), [])
        self.tester.look()
        self.assertEqual((self.starts, self.ai.jobs), (0, []))

    def engine_again(self):
        """The worker has tested it once more: it is all right."""
        self.engine()
        self.key(self.setup)

    def test_where_roodini_starts_no_engine_none_is_started(self):
        self.wanted()
        self.app.settings.autostart = False
        for _ in range(3):
            self.tester.look()
        self.assertEqual((self.starts, self.ai.jobs), (0, []))
        self.up = True  # she has started it herself
        self.looks()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL, True))

    def test_an_engine_that_was_stopped_by_hand_stays_stopped(self):
        """Whoever stops it wants the graphics card for something else, whatever is still to be tried."""
        self.wanted()
        self.up, self.ai.hold = True, threading.Event()
        thread = self.beside()
        until(lambda: self.ai.running)
        self.assertEqual(self.svc.stop_engine(), service.STOPPED + service.COMES_BACK)
        self.up = False
        thread.join(SECONDS)
        self.ai.hold = None
        for _ in range(5):
            self.tester.look()
        self.assertEqual((self.starts, self.proven(), self.tester._failed), (0, {}, set()), "and its end is no fault of the tool")
        self.key(self.setup)
        self.setup.open()
        self.key(self.setup)
        self.assertEqual((self.setup.view().key, self.setup.view().lines[-1]), ("testing", w.NOTE["asleep"]))
        self.up = True  # a job of her own has started it
        self.looks()
        self.assertEqual(self.proven(), dict.fromkeys(world.ALL, True))

    def test_stopped_by_hand_until_there_is_more_to_try(self):
        def one_more_part():
            self.model(PEOPLE)
            self.setup.wish.models.append(PEOPLE)
            self.setup.wish.save(self.base)
            until(lambda: PEOPLE in (self.key(self.setup), self.setup.untested())[1])

        def try_again():
            self.press(self.setup, "retest", "select")
            until(lambda: SELECT in (self.key(self.setup), self.setup.untested())[1])

        for name, wakes in (("one more part", one_more_part), ("Try again", try_again), ("Check everything", self.check)):
            with self.subTest(name):
                self.wanted(SMALL, SELECT)
                self.setup.wish.proven[SELECT] = {"ok": False, "seconds": 1.0, "why": "wrong", "at": time.time()}
                self.tester.look()
                self.svc._warm.join(SECONDS)
                self.svc.stop_engine()
                self.up, was = False, self.starts
                self.tester.look()
                self.assertEqual(self.starts, was)
                wakes()
                self.tester.look()
                self.svc._warm.join(SECONDS)
                self.assertEqual(self.starts, was + 1)
                self.setup.leave()

    def test_a_stop_in_the_middle_of_check_everything_holds_too(self):
        self.wanted()
        self.setup.open()
        self.check()
        self.assertEqual(self.key(self.setup), "check")
        self.tester.look()
        self.svc._warm.join(SECONDS)
        self.svc.stop_engine()
        self.up, was = False, self.starts
        self.tester.look()
        self.assertEqual(self.starts, was)
        self.assertEqual((self.key(self.setup), self.setup.view().lines[-1]), ("check", w.NOTE["asleep"]))

    def check(self):
        self.press(self.setup, "check")
        until(lambda: (self.key(self.setup), self.queued())[1] == [ENGINE])
        self.engine_again()

    def test_not_on_an_engine_that_is_about_to_end(self):
        """It was asked to end, and answers for two seconds more: a test would end with it, as if the tool were at fault."""
        self.wanted()
        self.up = True
        self.app.server.read_state = lambda: {"stop": True}
        self.tester.look()
        self.assertEqual(self.ai.jobs, [])
        self.app.server.read_state = dict
        self.tester.look()
        self.assertEqual(self.parts(), ["small"])

    def test_the_card_says_what_it_waits_for(self):
        """"Start the AI engine with PhotoCraft" is off: nobody starts it, and "Roodini tries each tool once" would stand there for ever."""
        self.wanted()
        self.app.settings.autostart = False
        self.setup.open()
        for start, screen in ((lambda: None, "testing"), (self.check, "check")):
            start()
            self.tester.look()
            self.assertEqual((self.key(self.setup), self.setup.view().lines[-1], self.setup.view().tones[-1]), (screen, w.NOTE["asleep"], "amber"))
        self.up = True
        self.looks()
        self.assertEqual(self.key(self.setup), "checked")
        self.assertNotIn(w.NOTE["asleep"], self.setup.view().lines)

    def test_a_part_that_is_taken_off_while_it_is_tried(self):
        """The test ends at once, for the engine holds the part's file, and that says nothing about the part."""
        self.wanted(SMALL, PEOPLE)
        self.up, self.ai.hold = True, threading.Event()
        thread = self.beside()
        until(lambda: self.ai.running)
        with patch.object(self.app, "remove_model"):
            self.press(self.setup, "remove", "small")
        thread.join(SECONDS)
        self.assertFalse(thread.is_alive())
        self.assertEqual((self.tester._failed, self.tester._anew, self.ai.bare), (set(), False, 0))
        self.assertIn(self.ai.jobs[0], self.ai.stopped)

    def test_a_part_that_failed_once_long_ago_has_both_tries_again(self):
        self.wanted(SMALL)
        self.ai.draw["small"] = lambda on: on.picture
        self.up = True
        self.tester.look()
        self.assertEqual(self.tester._failed, {SMALL})
        with patch.object(self.setup, "untested", return_value=[]):  # it was taken off, and has come again since
            self.tester.look()
        self.assertEqual(self.tester._failed, set())

    def test_check_everything_waits_for_nothing(self):
        self.wanted()
        self.looks()
        del self.ai.jobs[:], self.ai.graphs[:]
        self.press(self.setup, "check")
        until(lambda: (self.key(self.setup), self.queued())[1] == [ENGINE])
        self.engine_again()
        self.assertEqual(self.setup.view().key, "check")
        self.shown["stamp"] += 1  # she has just touched the picture
        self.svc.layers = [object()]
        self.looks()
        self.assertEqual(self.parts(), ["small", "people", "select", "change"])
        self.assertEqual(self.key(self.setup), "checked")

    def test_without_the_card_it_should_have_only_small_things_are_tried(self):
        self.ai.kind = "cpu"
        self.wanted()
        self.engine(cpu=True, why="nocard")
        self.key(self.setup)
        self.up = True
        for _ in range(3):
            self.tester.look()
        self.assertEqual(self.parts(), ["small"])

    def test_an_artist_who_came_before_sees_and_gets_nothing(self):
        """An engine, all models, no setup: not one request, no start."""
        self.everything()
        self.app.settings.comfy_dir = str(self.comfy)
        self.setup.start(0)
        self.assertEqual(self.key(self.setup), "")
        for _ in range(3):
            self.assertEqual(self.tester.look(), try_out.RESTING)
        self.assertEqual((self.starts, self.ai.jobs, self.setup.notice(), self.setup.bar_line()), (0, [], "", ""))

    def test_nor_does_one_whose_tools_work_on_another_computer(self):
        self.wanted()
        with patch.object(self.app.settings, "remote_fibo", True):
            for _ in range(3):
                self.assertEqual(self.tester.look(), try_out.RESTING)
        self.assertEqual((self.starts, self.ai.jobs), (0, []))

    def test_it_runs_by_itself(self):
        self.patch(patch.object(try_out, "NEXT", 0.01))
        self.wanted(SMALL, SELECT)
        self.svc.warm_up()  # as the companion's start does it
        until(lambda: self.proven() == {SMALL: True, SELECT: True})
        self.svc.warm_up()
        self.assertEqual([t.name for t in threading.enumerate()].count("Roodini tests"), 1)
        self.tester.end()
        self.tester._thread.join(SECONDS)
        self.assertFalse(self.tester._thread.is_alive())

    def test_a_test_ends_with_roodini(self):
        self.patch(patch.object(try_out, "NEXT", 0.01))
        self.wanted(SMALL)
        self.up, self.ai.hold = True, threading.Event()
        self.svc.warm_up()
        until(lambda: self.ai.running)
        self.svc.leave_view()
        until(lambda: self.ai.jobs[0] in self.ai.stopped)
        self.tester._thread.join(SECONDS)
        self.assertEqual((self.tester._thread.is_alive(), self.proven(), self.ai.left()), (False, {}, []))

    def test_a_look_that_fails_does_not_end_it(self):
        self.patch(patch.object(try_out, "NEXT", 0.01))
        self.patch(patch.object(try_out, "AGAIN", 0.01))
        self.wanted(SMALL)
        broken = [OSError("odd"), OSError("odd")]
        self.app.server.is_healthy = lambda _url=None: (_ for _ in ()).throw(broken.pop()) if broken else True
        self.tester.begin()
        until(lambda: self.proven() == {SMALL: True})


class WhatHasCome(Evening):
    """The moment a part has arrived the tools work, without a restart of anything."""

    def test_the_first_part_wakes_everything(self):
        self.svc.parts_came = Mock()
        rescans = self.patch_method("rescan_models")
        self.app.settings.comfy_dir = str(self.comfy)
        self.setup.start(0)
        self.setup.scene.sample = True
        self.assertEqual(self.key(self.setup), "plan")
        self.press(self.setup, "start")
        self.tester.look()
        self.assertEqual((rescans.call_count, self.starts), (0, 0))
        self.engine_part()
        self.assertTrue(self.app.has_model_for("remove"))
        self.svc._warm.join(SECONDS)
        self.assertGreaterEqual(rescans.call_count, 1)
        self.svc.parts_came.assert_called()
        self.assertEqual((self.up, self.svc.engine), (True, "ready"), "the first removal does not wait for the engine")

    def test_the_lists_know_a_part_before_it_is_said_to_work(self):
        """The lesson with the AI begins at that word, and Automatic must find LaMa by then."""
        seen = []
        self.svc.parts_came = lambda: seen.append("the lists")
        self.wanted(SMALL)
        self.setup.wish.got.pop(SMALL)
        self.tester.look()
        self.setup.wish.got[SMALL] = time.time()
        tried = self.setup.tried
        with patch.object(self.setup, "tried", lambda *a: (seen.append("it works"), tried(*a))):
            self.looks()
        self.assertEqual((seen, self.proven()), (["the lists", "it works"], {SMALL: True}))

    def engine_part(self):
        self.engine()
        downloads.ensure_bundled_nodes(self.comfy / "ComfyUI" / "custom_nodes")
        self.key(self.setup)
        self.tester.look()
        self.model(SMALL)
        self.key(self.setup)
        self.tester.look()

    def patch_method(self, name):
        mock = Mock(side_effect=getattr(self.svc, name))
        setattr(self.svc, name, mock)
        return mock

    def test_nothing_is_found_by_itself(self):
        """Another ComfyUI on this computer is only named by the setup; the one that GIMP's Roodini works with stays in use."""
        theirs = self.root / "theirs"
        for name in ("python_embeded/python.exe", "ComfyUI/main.py"):
            (theirs / name).parent.mkdir(parents=True, exist_ok=True)
            (theirs / name).write_text("x")
        self.theirs = [theirs]
        self.app.settings.comfy_dir = ""
        self.svc._find_comfy()
        self.assertEqual(self.app.settings.comfy_dir, "")
        config = self.root / "roaming" / "GIMP" / "3.2" / "Roodini" / "config.json"
        with patch.object(service, "gimp_comfy_dirs", return_value=[str(theirs)]):
            self.svc._find_comfy()
        self.assertEqual(self.app.settings.comfy_dir, str(theirs), config)


class HerOwnJobCounts(Evening):
    def runner(self, app, name, *, sent=True, picture=None):
        runner = service.WebRunner(app, "Object Removal", name)
        result = SimpleNamespace(images=[png(picture or try_out.shot(256).clean)])

        def job(progress, _preview, _cancel):
            progress(0.0, "Uploading selection...")
            if sent:
                progress(0.02, "Submitting workflow... (part 1 of 2)")
            return result

        self.assertIs(runner.run(job), result)
        self.setup.settle()

    def test_a_job_that_worked_needs_no_test(self):
        self.wanted()
        self.runner(self.app, "LaMa")
        self.runner(self.app, "RORem")
        self.assertEqual(self.proven(), {SMALL: True, PEOPLE: True})
        self.assertGreater(self.setup.wish.proven[SMALL]["seconds"], 0)
        self.looks()
        self.assertEqual(self.parts(), ["select", "change"])

    def test_what_proves_nothing(self):
        self.wanted()
        self.runner(self.app, "LaMa", sent=False)  # the patch without AI asks no engine
        self.runner(self.app, "LaMa", picture=Image.new("RGB", (64, 64)))
        self.runner(self.app, "Some other model")
        self.runner(SimpleNamespace(job_state=self.svc.state, settings=self.app.settings), "LaMa")  # on another computer
        self.assertEqual(self.proven(), {})

    def test_the_first_one_also_reads_the_part_from_the_drive(self):
        """The notice names the seconds from eight on: a graphics card would be called slow for ever after a slow drive's first job."""
        self.wanted()
        self.svc._model_worked("LaMa", 14.0, SimpleNamespace(images=[png(Engine.apple(try_out.shot(720)))]))
        self.setup.settle()
        self.assertEqual(self.setup.wish.proven[SMALL]["seconds"], setup_run.SLOW)
        self.setup.wish.proven.clear()
        self.engine(cpu=True, why="nocard")  # on the processor that is what one takes
        self.svc._model_worked("LaMa", 14.0, SimpleNamespace(images=[png(Engine.apple(try_out.shot(720)))]))
        self.setup.settle()
        self.assertAlmostEqual(self.setup.wish.proven[SMALL]["seconds"], 14.0)

    def test_nothing_is_noted_where_the_whole_profile_works_on_another_computer(self):
        self.wanted()
        with patch.object(self.app.settings, "remote_fibo", True):
            self.runner(self.app, "LaMa")
        self.assertEqual((self.proven(), self.svc.engine), ({}, ""))

    def test_it_never_spoils_a_finished_job(self):
        self.wanted()
        runner = service.WebRunner(self.app, "Object Removal", "LaMa")
        for result in (None, SimpleNamespace(images=[]), SimpleNamespace(images=[b"odd"])):
            self.assertIs(runner.run(lambda progress, _p, _c, result=result: progress(0.0, "Submitting workflow...") or result), result)
        self.assertEqual(self.proven(), {})

    def test_it_takes_back_what_a_test_said(self):
        self.wanted()
        self.setup.tried(PEOPLE, {"ok": False, "seconds": 3.0, "why": "wrong"})
        self.setup.settle()
        self.runner(self.app, "RORem")
        self.assertTrue(self.setup.wish.proven[PEOPLE]["ok"])

    def test_without_a_setup_nothing_is_noted(self):
        self.runner(self.app, "LaMa")
        self.assertIsNone(self.setup.wish)

    def test_an_engine_that_does_not_start_for_her_job(self):
        """The setup's card opens and says why, in place of a sentence with the engine's log."""
        self.wanted()
        self.start_fails = EngineDidNotStart("ComfyUI did not start at http://127.0.0.1:8188 (gave up). Last lines: Traceback", "crash", "x")
        self.svc.show_setup = Mock()
        self.svc.state.state = "running"
        with patch.object(self.svc.selection, "run", lambda app, *_: app.server.ensure_running()):
            self.svc._job("select", {"action": "click"})
        state = self.svc.state.snapshot()
        self.assertEqual((state["state"], state["message"], state["detail"], state["actions"]), ("error", outcome.ENGINE_STOPS, "", []))
        self.assertEqual(str(self.svc._pick_error), outcome.ENGINE_STOPS)
        self.svc.show_setup.assert_called_once_with()
        self.key(self.setup)
        self.assertEqual(self.queued(), [ENGINE])
        self.svc.layers = [Mock()]  # a + More, while the results of the first run wait: the Computer bar says it
        with patch.object(self.svc.selection, "run", lambda app, *_: app.server.ensure_running()):
            self.svc._job("select", {"action": "click"})
        self.svc.show_setup.assert_called_once_with()
        self.svc.layers = []
        self.setup.wish.made = 0  # an artist who came before the setup: as it always was
        with patch.object(self.svc.selection, "run", lambda app, *_: app.server.ensure_running()):
            self.svc._job("select", {"action": "click"})
        self.assertIn("did not start", self.svc.state.snapshot()["message"])
        self.assertIn("Traceback", self.svc.state.snapshot()["detail"])
        self.svc.show_setup.assert_called_once_with()

    def test_the_words_are_as_plain_as_the_setups(self):
        for text in (outcome.ENGINE_STOPS, service.STOPS_SOON):
            self.assertLessEqual(max(len(s.split()) for s in text.split(". ")), 24)
            self.assertNotRegex(text, r"ComfyUI|CUDA|GPU|log")


class HerOwnPick(picks.Case):
    def test_the_tester_hears_of_every_job_once_it_runs(self):
        seen = []
        self.svc.tester = Mock(give_way=lambda: seen.append(self.svc.busy()))
        self.click()
        self.over()
        self.assertEqual(seen, [True])

    def test_a_pick_that_worked_counts(self):
        self.svc.setup = Mock(spec=setup_run.Setup)
        self.svc.setup.wish = world.Wish(made=1.0, models=[SMALL, world.SELECT_SMALL])
        self.click()
        self.over()
        self.assertEqual([c.args[0] for c in self.svc.setup.worked.call_args_list], [world.SELECT_SMALL])
        with patch.object(self.svc.app.settings, "remote_fibo", True):  # the whole profile works on another computer now
            self.click()
            self.over()
        self.model.found = wevisone.NothingFound("nothing there")
        self.click()
        self.over()
        self.assertEqual(self.svc.setup.worked.call_count, 1)

    def test_a_pick_that_asks_no_engine_does_not(self):
        """The object was lit already: exactly that one goes in."""
        self.svc._select_worked = Mock()
        with patch.object(service, "lit_in", return_value=Mock()):
            self.click()
            self.over()
        self.svc._select_worked.assert_not_called()
        self.click()
        self.over()
        self.svc._select_worked.assert_called_once()

    def test_it_waits_for_an_engine_that_is_started_again(self):
        """Asked now, the engine that is just stopping would answer and then be gone."""
        ready = threading.Event()
        self.svc._warm, self.svc.renewing = threading.Thread(target=ready.wait, args=(SECONDS,), daemon=True), True
        self.svc._warm.start()
        self.click()
        time.sleep(0.1)
        self.assertEqual(self.model.asked, [])
        ready.set()
        self.over()
        self.assertEqual(len(self.model.asked), 1)


class TheWords(unittest.TestCase):
    def test_every_reason_has_its_sentence(self):
        for why in ("memory", "wrong", "empty", "time"):
            self.assertIn(why, w.REASON)


if __name__ == "__main__":
    unittest.main()
