# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Whether a part of the AI works on this computer: one tiny job on the running engine for each, with a picture drawn in memory.
It runs beside everything else: never while the person works, nothing of it reaches PhotoCraft or the lists of what they chose."""

from __future__ import annotations

import io
import math
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

from roodini import catalog, engine_files, hardware, workflow
from roodini.backend import (
    GenerationCancelled,
    GenerationTimeout,
    InpaintRequest,
    ModelSpec,
    OutOfMemory,
    Sampling,
    Txt2ImgRequest,
)
from roodini.backends.comfy import ComfyBackend
from roodini.comfy_api import ComfyApiError, ComfyClient, ComfyExecutionError, note_version
from roodini.config import engine_state
from roodini.setup_plan import PART_OF

from . import engine_pictures
from .setup_run import SLOW, Setup
from .wevisone import DEFAULT_QUERY, NothingFound, WeVisOne

SIDE = {"small": 256, "people": 512, "select": 512, "change": 512}  # of the picture, in pixels
# Without a graphics card it is the time that counts, and a small removal is about this large.
ON_PROCESSOR = 720
# RORem needs them to take the disc away: with 4 it left an orange one, with 8 nothing of it.
STEPS = 12
WORDS = "a red apple on a white table"
SEED = 7
LONGEST = 600.0  # seconds for one job. On four cores Select's took 125, everything on a graphics card under 5
QUIET = 20.0  # seconds nobody has touched the picture before a large part is tried
# What sound engines gave: redness -15 to -18, 2 to 4 from the gradient, grain under 1. The disc still there: 39 and more, 72 and more.
# Black is 185 away, grey 57; fine noise on the right colour has as much grain as it is strong.
REDNESS, AWAY, GRAIN = 20, 30, 8
OVERLAP = 0.6  # of what Select found with the disc. Sound engines gave 1.0
VARIED = 12  # how much the tones of a painted picture differ from place to place: photos 35 and more, noise under 10, black 0
NEXT, RESTING = 1.0, 5.0  # seconds from one look to the next: something is on its way or untested, nothing is
AGAIN = 60.0  # seconds until an engine that did not start is started again for a test, four times as long after each time


@dataclass(frozen=True)
class Shot:
    """The picture the parts are tried on: a soft gradient with a red disc in its middle."""

    picture: Image.Image
    mask: Image.Image  # the disc with a small margin, as somebody would select it
    clean: Image.Image  # the same without the disc
    disc: Image.Image


def shot(side: int) -> Shot:
    ramp = Image.linear_gradient("L").resize((side, side))
    clean = Image.merge("RGB", [ramp.point([low + (high - low) * i // 255 for i in range(256)])
                                for low, high in ((120, 170), (140, 185), (165, 205))])

    def round_one(image: Image.Image, margin: int, fill) -> Image.Image:
        out = side // 2 - side // 8 - margin
        ImageDraw.Draw(image).ellipse([out, out, side - out, side - out], fill=fill)
        return image

    return Shot(round_one(clean.copy(), 0, (205, 35, 30)), round_one(Image.new("L", clean.size), 6, 255), clean,
                round_one(Image.new("L", clean.size), 0, 255))


# whether it came out right -------------------------------------------------------------------------------------------


def gone(result: Image.Image, on: Shot) -> bool:
    """The disc was taken away, and what is in its place belongs there: neither black nor noise."""
    im = result.convert("RGB").resize(on.clean.size)
    red, green, _blue = ImageStat.Stat(im, on.mask).mean
    return red - green < REDNESS and _apart(im, on.clean, on.mask) < AWAY and _apart(im, _soft(im), on.mask) < GRAIN


def found(matte: Image.Image, on: Shot) -> bool:
    """What Select found under a click on the disc is the disc."""
    seen = matte.convert("L").resize(on.disc.size).point(lambda v: 255 if v > 127 else 0)
    both, either = (_white(op(seen, on.disc)) for op in (ImageChops.darker, ImageChops.lighter))
    return both >= OVERLAP * either


def painted(result: Image.Image) -> bool:
    """There is something on the picture. Noise differs from pixel to pixel, but not from one part of it to the next."""
    return max(ImageStat.Stat(result.convert("RGB").resize((8, 8), Image.Resampling.BOX)).stddev) > VARIED


def _apart(one: Image.Image, other: Image.Image, mask: Image.Image) -> float:
    return max(ImageStat.Stat(ImageChops.difference(one, other), mask).mean)


def _soft(im: Image.Image) -> Image.Image:
    return im.filter(ImageFilter.GaussianBlur(im.width / 32))


def _white(im: Image.Image) -> int:
    return im.histogram()[255]


# the jobs ------------------------------------------------------------------------------------------------------------


def erasing(model: ModelSpec, on: Shot, seed: int = SEED) -> InpaintRequest:
    """Take the disc away, for the two parts that remove."""
    side = on.picture.width
    words, no = workflow.ERASER_PROMPTS.get(model.effective_template, ("", ""))
    sampling = Sampling(steps=1 if model.prompt_free else STEPS, cfg=1.0, sampler="euler", scheduler="normal", seed=seed)
    return InpaintRequest(_png(on.picture), _png(on.mask), side, side, side, side, words, no, model, sampling, grow=4, feather=4,
                          prefill_style="border")


def painting(model: ModelSpec) -> Txt2ImgRequest:
    return Txt2ImgRequest(SIDE["change"], SIDE["change"], WORDS, "", model, Sampling(steps=STEPS, cfg=6.0, seed=SEED))


class _Finder(WeVisOne):
    """Select, on the engine that is tried and on no other: a profile can name one of its own for it."""

    def __init__(self, client: ComfyClient, profile: Any) -> None:
        super().__init__(profile)
        self._engine = client

    def _client(self, _app, _progress, _cancel, *, start=True):
        return self._engine


def run(model: str, app: Any, cancel: Callable[[], bool], started: Callable[[ComfyBackend], None] = lambda _backend: None) -> dict[str, Any]:
    """Try ``model`` once: ``{"ok", "seconds", "why"}`` (``why``: memory, wrong, empty, time), as ``Setup.tried`` takes it. ``started``
    is told the backend before the job goes to it.

    What says nothing about the model is raised: GenerationCancelled when ``cancel`` wanted it, and BackendUnavailable where there is
    no engine to try it on."""
    part, began, seconds, why = PART_OF[model], time.monotonic(), 0.0, ""
    url = app.server.ensure_running(None, cancel)

    def stop() -> bool:
        return cancel() or time.monotonic() - began > LONGEST

    try:
        backend = ComfyBackend(url, request_timeout=LONGEST, logger=app.log, shared_queue=True)  # stops its own prompt, never another one
        stats = backend.client.system_stats()
        note_version(url, (stats.get("system") or {}).get("comfyui_version"))  # else a running prompt cannot be stopped by its id
        started(backend)
        began = time.monotonic()
        if part == "small":
            on = shot(ON_PROCESSOR if hardware.backend_device(stats)[0] == "cpu" else SIDE[part])
            seconds, right = _erase(backend, app, model, on, stop)
            if right and seconds > SLOW:  # the first one also reads the part from the drive: only a second one says how long each takes
                seconds = min(seconds, _erase(backend, app, model, on, stop, SEED + 1)[0])
        elif part == "people":
            seconds, right = _erase(backend, app, model, shot(SIDE[part]), stop)
        elif part == "select":
            on = shot(SIDE[part])
            matte = _Finder(ComfyClient(url, timeout=30), app.paths.base).mask(app, on.picture, DEFAULT_QUERY, (0.5, 0.5), lambda *_: None, stop)
            right = found(matte, on)
        else:
            right = painted(_picture(backend.txt2img(painting(_spec(app, model)), cancel=stop)))
        why = "" if right else "wrong"
    except Exception as err:  # noqa: BLE001 - whatever it is, this part does not work here
        if cancel():
            raise GenerationCancelled("the engine was wanted for something else") from err
        app.log.warning("the test of %s: %s", model, "".join(traceback.format_exception_only(type(err), err)).strip())
        why = "time" if stop() else _reason(err)
    return {"ok": not why, "seconds": round(seconds or time.monotonic() - began, 2), "why": why}


def worth(result: Any, seconds: float, slow: bool = True) -> float:
    """What a job of the person's own says about its model: the seconds a removal of the usual size takes, 0 when its picture is one
    single colour, as it comes from a graphics card that goes wrong. ``slow``: the engine works on the processor. A graphics card needs
    a second or two: what a job took beyond SLOW, it was reading the part from the drive, and the next one does not."""
    im = _picture(result).convert("RGB")
    if all(high - low < 4 for low, high in im.getextrema()):
        return 0.0
    seconds *= min(1.0, ON_PROCESSOR ** 2 / (im.width * im.height))
    return max(0.01, seconds if slow else min(seconds, SLOW))


def on_the_processor(app: Any, wish: Any) -> bool:
    """The engine of this computer does without a graphics card, as far as that is known without asking it."""
    said = engine_state(wish.engine_dir) if wish.engine_dir else {}
    return bool(said.get("cpu")) or "--cpu" in str(app.settings.extra_server_args or "").split()


def _reason(err: Exception) -> str:
    if isinstance(err, OutOfMemory) or (isinstance(err, ComfyExecutionError) and err.is_out_of_memory):
        return "memory"
    if isinstance(err, GenerationTimeout) or (isinstance(err, ComfyApiError) and "timed out" in str(err)):  # Select waits six minutes
        return "time"
    return "wrong" if isinstance(err, NothingFound) else "empty"


def _erase(backend: ComfyBackend, app: Any, model: str, on: Shot, stop: Callable[[], bool], seed: int = SEED) -> tuple[float, bool]:
    request, began = erasing(_spec(app, model), on, seed), time.monotonic()
    result = backend.inpaint(request, cancel=stop)
    return time.monotonic() - began, gone(_picture(result), on)


def _spec(app: Any, model: str) -> ModelSpec:
    return catalog.model_spec_for(catalog.by_id(app.catalog, model), app.catalog, app.models_root)


def _picture(result: Any) -> Image.Image:
    im = Image.open(io.BytesIO(result.images[0]))
    im.load()
    return im


def _png(im: Image.Image) -> bytes:
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


# when ----------------------------------------------------------------------------------------------------------------


def next_part(setup: Any, service: Any, quiet: float = math.inf) -> str:
    """The model to try now, "" for none: Setup's untested ones, while nothing else is going on. ``quiet``: for how many seconds nobody
    has touched the picture. Small removals do not wait for that, for the lesson with the person waits for them. Whoever has pressed Check everything
    waits for all of them."""
    if service.busy() or service.engine == "starting":
        return ""
    asked, calm = _asked(setup), quiet >= QUIET and not service.layers and not _without_its_card(setup.wish)
    return next((m for m in setup.untested() if asked or calm or PART_OF.get(m) == "small"), "")


def _asked(setup: Any) -> bool:
    """Check everything was pressed, and the card says that every tool is tried now."""
    view = setup.view()
    return view is not None and view.key == "check"


def _without_its_card(wish: Any) -> bool:
    """Roodini's engine works on the processor although it was to use the graphics card. That is being sorted out, and a large part
    would keep the processor busy for minutes."""
    said = engine_state(wish.engine_dir) if wish and wish.engine_dir and not wish.cpu else {}
    return bool(said.get("cpu"))


class Tester:
    """Tries the parts of this computer's AI one after the other, on a thread of its own.

    A job of the person's own comes first at any moment. The service says so as soon as one runs (``give_way``), and a test that begins
    in the same moment looks for one after it can be stopped itself: whichever comes second sees the other."""

    def __init__(self, service: Any) -> None:
        self.service = service
        self._lock = threading.Lock()
        self._stop: threading.Event | None = None  # of the test that runs now
        self._backend: ComfyBackend | None = None  # what that one runs on
        self._thread: threading.Thread | None = None
        self._over = threading.Event()
        self._shown: Any = None  # the picture as it was last, and since when it is like that
        self._since = time.monotonic()
        self._came: set[str] | None = None  # the parts that were here at the last look
        self._failed: set[str] = set()  # have failed once
        self._anew = False  # the engine is to be started again before the next test
        self._stopped = False  # the person has stopped the engine: no test starts it behind their back
        self._todo: set[str] = set()  # what was still to be tried at the last look
        self._starts, self._start_at = 0, 0.0  # starts of the engine that came to nothing, and when the next one is tried

    def begin(self) -> None:
        """Look for something to try from now on, as long as the companion runs. Costs nothing where there is no setup."""
        if self._thread is None and isinstance(self.service.setup, Setup):
            self._thread = threading.Thread(target=self._run, name="Roodini tests", daemon=True)
            self._thread.start()

    def end(self) -> None:
        self._over.set()
        self.give_way()

    def rest(self) -> None:
        """"Stop the AI engine" was pressed. No test starts it again until a job of the person's own has, or there is more to try."""
        setup = self.service.setup
        self._todo = set(setup.untested()) if isinstance(setup, Setup) else set()
        self._stopped, self._starts, self._start_at = True, 0, 0.0
        self.give_way()

    def at_work(self) -> bool:
        """A test runs now, or is about to."""
        with self._lock:
            return self._stop is not None

    def give_way(self) -> None:
        """A job of the person's own begins: the test that runs, if there is one, ends now and comes later. Never waits."""
        with self._lock:
            stop, backend = self._stop, self._backend
        if stop is not None:
            stop.set()
            if backend is not None:  # its own wait would tell the engine within a second; this is at once
                threading.Thread(target=self._tell, args=(backend,), name="Roodini test ends", daemon=True).start()

    @staticmethod
    def _tell(backend: ComfyBackend) -> None:
        try:
            backend.cancel(stop_running=True)
        except Exception:  # noqa: BLE001 - its own wait does the same
            pass

    def _run(self) -> None:
        pause = NEXT
        while not self._over.wait(pause):
            try:
                pause = self.look()
            except Exception:  # noqa: BLE001 - the next look may do better
                self.service.app.log.warning("the tests of the tools: %s", traceback.format_exc())
                pause = AGAIN

    def look(self) -> float:
        """One look: what has come, and whether something is to be tried now. The seconds until the next one."""
        setup, service = self.service.setup, self.service
        wish = setup.wish
        if not setup.offered or wish is None or not wish.made:
            return RESTING
        quiet, came = self._quiet(), set(wish.got)
        if self._came is not None and came - self._came:
            service.something_came()
        self._came = came
        todo = setup.untested()
        if set(todo) - self._todo:  # one more part, Try again or Check everything: the person wants that
            self._stopped = False
        self._todo = set(todo)
        self._failed &= self._todo
        setup.scene.asleep = bool(todo) and not self._may_start() and not service.app.server.is_healthy()
        model = next_part(setup, service, quiet) if todo else ""
        if model:
            self._try(model)
        return NEXT if todo or not wish.finished else RESTING

    def _quiet(self) -> float:
        """The seconds since somebody has last changed, selected, moved or chosen something in PhotoCraft, or typed or pressed
        something on Roodini's own cards: whoever writes what is to be painted is about to run it."""
        watcher = self.service.watcher
        now, shown = time.monotonic(), watcher.snapshot() if watcher is not None else {}
        shown = repr([shown.get(k) for k in ("documentKey", "view", "stamp")])
        if shown != self._shown:
            self._shown, self._since = shown, now
        return now - max(self._since, self.service.hands_on)

    def _try(self, model: str) -> None:
        setup, service, stop = self.service.setup, self.service, threading.Event()

        def cancel() -> bool:  # also when it is not to be tried any more: it is taken off, or the engine is wanted for something else
            return stop.is_set() or self._over.is_set() or service.busy() or model not in setup.untested()

        with self._lock:
            self._stop = stop
        try:
            if cancel() or not self._engine_is_there():
                return
            said = self._once(model, cancel)
        except GenerationCancelled:
            return  # later
        finally:
            with self._lock:
                self._stop = self._backend = None
        service.app.log.info("the test of %s: %s", model, said)
        if not said["ok"] and model not in self._failed:  # an engine that went wrong once stays wrong, or it does not know its add-ons yet
            self._failed.add(model)
            self._anew = True
            return
        setup.tried(model, said)
        end = time.monotonic() + 10
        while model not in setup.wish.proven and time.monotonic() < end and not self._over.wait(0.05):
            pass  # Setup notes it on its own thread: until then the part would look untested

    def _once(self, model: str, cancel: Callable[[], bool]) -> dict[str, Any]:
        """One test, and nothing of it stays in the engine's folders."""
        known = engine_pictures.known_sources(self.service)
        job, token = engine_files.begin(here=lambda url: engine_pictures.on_this_computer(url, known))
        try:
            return run(model, self.service.app, cancel, self._runs_on)
        finally:
            engine_files.end(token)
            engine_files.clean_up(job, log=self.service.app.log)

    def _runs_on(self, backend: ComfyBackend) -> None:
        with self._lock:
            self._backend = backend

    def _engine_is_there(self) -> bool:
        """The engine answers and has nothing to do. One that does not answer is started as for any job, and tried at a later look. It
        stops by itself like after any job, for only the start of a test counts as use."""
        service, now, ours = self.service, time.monotonic(), self._may_start()
        if service.app.server.is_healthy():
            if service.app.server.read_state().get("stop"):
                return False  # it was asked to end, and answers for some seconds more
            self._starts, self._start_at, self._stopped = 0, 0.0, False
            service.engine_works()  # also one that came up only after nobody waited for it any more
            if self._somebody_works():
                return False
            if self._anew and ours:
                self._anew = not service.start_engine(anew=True)
                return False
            self._anew = False
            return True
        if ours and now >= self._start_at:
            self._start_at = now + AGAIN * 4 ** min(self._starts, 4)
            self._starts += 1
            self._anew = False
            service.start_engine()
        return False

    def _may_start(self) -> bool:
        return self.service.starts_engine() and not self._stopped

    def _somebody_works(self) -> bool:
        """The engine has something to do already: a question of Select's light, or a job of GIMP's Roodini."""
        try:
            queue = ComfyClient(self.service.app.server.url(), timeout=5).queue()
        except ComfyApiError:
            return True
        return bool(queue.get("queue_running") or queue.get("queue_pending"))
