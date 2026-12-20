# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Banana API with recorded replies only: no account, no network, no paid request.

Banana API is Generate only: it is never offered a picture task and never sent a picture, a selection or a
reference. The real cloud_http.Client runs against a fake HTTPS opener that records every request."""

from __future__ import annotations

import io
import json
import logging
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

from roodini_photocraft import (  # noqa: E402
    cloud_banana,
    cloud_catalog,
    cloud_http,
    cloud_images,
    cloud_jobs,
    cloud_route,
    generate,
    outcome,
)
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.cloud_menu import CloudMenu  # noqa: E402
from roodini_photocraft.cloud_settings import PROVIDERS, SENDS, CloudSettings  # noqa: E402
from roodini_photocraft.service import AUTO_EDIT, AUTO_REMOVAL, JobState, Service  # noqa: E402

from roodini.backend import GenerationCancelled  # noqa: E402
from roodini.geometry import Rect  # noqa: E402

KEY = "bn-unit-only-0123456789"
BASE = "https://api.bananaapi.io/api/v1/nanobanana/"
RESULT = "https://file.bananaapi.io/results/abc.png"
TASK = "task_7f3a"


def png(color="#4182c8", size=(1376, 768)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    return out.getvalue()


class Wire:
    """A fake HTTPS opener: ``answer(method, url, body)`` returns (status, reply); a status other than 200 is raised
    as urllib's HTTPError, as a real server's error would be."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def open(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.calls.append(SimpleNamespace(method=request.get_method(), url=request.full_url,
                                          headers=dict(request.header_items()), body=body, raw=request.data))
        status, reply = self.answer(request.get_method(), request.full_url, body)
        if isinstance(reply, Exception):
            raise reply
        data = reply if isinstance(reply, bytes) else json.dumps(reply).encode("utf-8")
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(data))
        return io.BytesIO(data)


class Server:
    """Banana API as its docs describe it: submit, a few reads while it works, then the finished record."""

    def __init__(self, waits=2, record=None, submit=None, picture=None):
        self.waits = waits
        self.record = record or {"successFlag": 1, "creditsConsumed": 8,
                                 "response": {"resultImageUrl": RESULT, "resultImageUrls": [RESULT]}}
        self.submit = submit or (200, {"code": 200, "msg": "success", "data": {"taskId": TASK}})
        self.picture = picture or png()
        self.reads = 0

    def __call__(self, method, url, body):
        if method == "POST":
            return self.submit
        if url.startswith(BASE + "record-info?"):
            self.reads += 1
            if self.reads <= self.waits:
                return 200, {"code": 200, "msg": "success", "data": {"taskId": TASK, "successFlag": 0}}
            return 200, {"code": 200, "message": "success", "data": {"taskId": TASK, **self.record}}
        return 200, self.picture


class Base(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.server = Server()
        self.wire = Wire(lambda *args: self.server(*args))
        self.stack.enter_context(patch.object(cloud_http.urllib.request, "build_opener", lambda *_a: self.wire))
        self.stack.enter_context(patch.object(cloud_banana, "POLL", (0.01,)))
        self.cancel = False

    def check(self):
        if self.cancel:
            raise GenerationCancelled("cancel")

    def client(self, timeout=30):
        return cloud_http.Client("bananaapi", self.check, timeout=timeout)

    def render(self, size=(1376, 768), client=None, model=None):
        client = client or self.client()
        return cloud_images.render("bananaapi", KEY, "generate", "a poster that says OPEN", size, None, None, client,
                                   model=model), client


class Requests(Base):
    def test_submit_poll_and_download(self):
        result, client = self.render(size=(1600, 900))
        submit, *reads, download = self.wire.calls
        self.assertEqual((submit.method, submit.url), ("POST", BASE + "generate-3"))
        self.assertEqual(submit.headers["Authorization"], "Bearer " + KEY)
        self.assertEqual(submit.body, {"prompt": "a poster that says OPEN", "resolution": "1K", "aspectRatio": "16:9",
                                       "outputFormat": "png"})
        self.assertNotIn("callBackUrl", submit.body)
        self.assertEqual(len(reads), 3)
        for read in reads:
            self.assertEqual((read.method, read.url, read.body), ("GET", BASE + "record-info?taskId=" + TASK, None))
            self.assertEqual(read.headers["Authorization"], "Bearer " + KEY)
        self.assertEqual((download.method, download.url, download.headers), ("GET", RESULT, {}))  # never the key
        self.assertEqual(result.size, (1600, 900))
        self.assertAlmostEqual(client.cost[0], 0.04)
        self.assertEqual(client.cost[1], 8)
        self.assertEqual(client.notes, [])

    def test_the_nearest_ratio_is_drawn_and_said(self):
        _result, client = self.render(size=(1000, 760))
        self.assertEqual(self.wire.calls[0].body["aspectRatio"], "4:3")
        self.assertEqual(client.notes, ["Banana API draws set shapes, so it drew 4:3; Roodini fitted the result to "
                                        "1000 × 760."])
        for size, ratio in (((1024, 1024), "1:1"), ((1920, 1080), "16:9"), ((2100, 900), "21:9"),
                            ((800, 1000), "4:5"), ((768, 1365), "9:16"), ((1200, 800), "3:2"), ((900, 1200), "3:4"),
                            ((1000, 1500), "2:3"), ((1250, 1000), "5:4"), ((3000, 1000), "21:9")):
            self.assertEqual(cloud_banana.ratio(size), ratio, size)
        self.assertEqual([cloud_banana.resolution(s) for s in ((1024, 1024), (1633, 918), (2048, 2048), (4096, 2304))],
                         ["1K", "1K", "2K", "4K"])

    def test_polls_slow_down_and_never_hammer(self):
        waits = []
        self.server.waits = 9
        client = self.client()
        client.pause = waits.append
        with patch.object(cloud_banana, "POLL", (4, 4, 5, 6, 8, 10)):
            self.render(client=client)
        self.assertEqual(waits, [4, 4, 5, 6, 8, 10, 10, 10, 10, 10])
        self.assertTrue(all(w >= 3 for w in waits))

    def test_cancel_stops_the_polls(self):
        self.server.waits = 10_000

        def answer(method, url, body):
            if self.server.reads >= 3:
                self.cancel = True
            return self.server(method, url, body)

        self.wire.answer = answer
        with self.assertRaises(GenerationCancelled):
            self.render()
        posts = [c for c in self.wire.calls if c.method == "POST"]
        self.assertEqual(len(posts), 1)
        self.assertLessEqual(len(self.wire.calls), 5)

    def test_a_task_that_never_finishes_times_out(self):
        self.server.waits = 10_000
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render(client=self.client(timeout=0.4))
        self.assertEqual(outcome.cloud("Banana API", "Nano Banana 3", str(caught.exception)).args[0],
                         "Banana API gave no result in time. No other model was run.")
        self.assertEqual(sum(c.method == "POST" for c in self.wire.calls), 1)
        self.assertEqual(cloud_http.TIMEOUTS["bananaapi"], 300)

    def test_results_come_only_from_an_allowed_host(self):
        self.server.record = dict(self.server.record, response={"resultImageUrl": "https://elsewhere.example/x.png"})
        with self.assertRaises(cloud_http.CloudError):
            self.render()
        self.assertFalse(any("elsewhere" in c.url for c in self.wire.calls))
        self.server.record = dict(self.server.record, response={"resultImageUrl": "http://file.bananaapi.io/x.png"})
        with self.assertRaises(ValueError):
            self.render()

    def test_the_task_id_is_checked_before_it_is_used(self):
        self.server.submit = (200, {"code": 200, "msg": "success", "data": {"taskId": "../../x?y"}})
        with self.assertRaises(ValueError):
            self.render()
        self.assertEqual(len(self.wire.calls), 1)

    def test_unconfirmed_models_stay_off(self):
        self.assertEqual(set(cloud_images.MODEL_OPTIONS["bananaapi"]), {"generate-3"})
        self.assertFalse(cloud_banana.OFFER_UNCONFIRMED)
        with self.assertRaises(ValueError):
            self.render(model="generate-pro")
        self.assertEqual(self.wire.calls, [])


class Errors(Base):
    def failed(self, *, submit=None, record=None, status=200):
        if submit is not None:
            self.server.submit = (status, submit)
        if record is not None:
            self.server.record = record
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render()
        said = outcome.cloud("Banana API", "Nano Banana 3", str(caught.exception))
        self.assertNotIn(KEY, said.args[0] + said.detail)
        return said.args[0]

    def test_codes_in_the_reply(self):
        cases = (
            (401, "Banana API did not accept your key. Replace it in Cloud services."),
            (400, "Banana API could not take this request. Try other words or another size."),
            (404, "Banana API could not return a usable picture with Nano Banana 3."),
            (500, "Banana API had a problem of its own. Try again later."),
        )
        for code, words in cases:
            with self.subTest(code=code):
                line = self.failed(submit={"code": code, "msg": "private " + KEY})
                self.assertEqual(line, words + " No other model was run.")

    def test_http_statuses(self):
        self.assertEqual(self.failed(submit={"code": 401, "msg": "Unauthorized"}, status=401),
                         "Banana API did not accept your key. Replace it in Cloud services. No other model was run.")

    def test_an_undocumented_message_is_shown_plainly(self):
        line = self.failed(submit={"code": 402, "msg": "Insufficient credits, please top up"})
        self.assertEqual(line, 'Banana API answered: "Insufficient credits, please top up". No other model was run.')
        for message in ("See https://bananaapi.io/billing", "x" * 200, "Key " + KEY + " is out of credit",
                        "<script>", None, 7):
            with self.subTest(message=message):
                line = self.failed(submit={"code": 429, "msg": message})
                self.assertEqual(line, "Banana API could not return a usable picture with Nano Banana 3. "
                                       "No other model was run.")

    def test_a_refused_prompt(self):
        record = {"successFlag": 3, "errorCode": 422, "errorMessage": "The prompt was flagged as sensitive"}
        self.assertEqual(self.failed(record=record), "Banana API refused the prompt as sensitive. Change the words "
                                                     "and try again. No other model was run.")
        record = {"successFlag": 2, "errorCode": 500, "errorMessage": "Create task failed"}
        self.assertEqual(self.failed(record=record), 'Banana API answered: "Create task failed". '
                                                     "No other model was run.")

    def test_no_internet_says_so(self):
        self.wire.answer = lambda *a: (200, urllib.error.URLError("no network in tests"))
        with self.assertRaises(cloud_http.CloudError) as caught:
            self.render()
        self.assertEqual(outcome.cloud("Banana API", "Nano Banana 3", str(caught.exception)).args[0],
                         "Could not reach Banana API. Check the internet connection. No other model was run.")


class NeverAPicture(unittest.TestCase):
    """Banana API takes input pictures only as public links, so it is never offered a picture task."""

    def test_never_offered_for_a_picture_task(self):
        for task in ("edit", "remove", "outpaint"):
            pool, chosen = cloud_route.options({"bananaapi"}, task, "Replace the bench with a lamp")
            self.assertEqual((set(pool), chosen), ({"local"}, "local"), task)
            self.assertNotIn(("bananaapi", task), cloud_images.MODELS)
            self.assertEqual(cloud_jobs.automatic_providers(("bananaapi",), task, "Replace the bench", share=0.3,
                                                            edge=True), ())
        self.assertEqual(cloud_route.options({"bananaapi"}, "generate", "a poster")[1], "bananaapi")
        self.assertNotIn("bananaapi", cloud_images.SENDS_PICTURES)
        rows = [r for r in cloud_catalog.builtin() if r["provider"] == "bananaapi"]
        self.assertEqual([(r["id"], r["tasks"]) for r in rows], [("cloud:bananaapi:generate-3", ["generate"])])
        self.assertEqual(SENDS["bananaapi"], "Sends only your prompt; never your picture.")
        self.assertEqual(PROVIDERS["bananaapi"], ("Banana API", "BANANAAPI_API_KEY"))

    def test_the_menus_refuse_it_for_picture_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            menu = CloudMenu(folder)
            for tasks in (["edit"], ["remove"], ["outpaint"], ["generate", "edit"]):
                with self.assertRaises(ValueError):
                    menu.set_model("cloud:bananaapi:generate-3", tasks)
            with patch.dict(os.environ, {"BANANAAPI_API_KEY": KEY}):
                settings = CloudSettings(folder)
                settings.configure({"enabled": True, "allow_images": True,
                                    "providers": {"bananaapi": {"enabled": True}}})
                settings.set_model("cloud:bananaapi:generate-3", ["generate"])
                self.assertEqual([c[0] for c in settings.choices("generate")], ["cloud:bananaapi:generate-3"])
                for task in ("edit", "remove", "outpaint"):
                    self.assertEqual(settings.choices(task), [])
                    with self.assertRaises(ValueError):
                        settings.manual("cloud:bananaapi:generate-3", task)

    def test_the_adapter_refuses_pictures_before_sending(self):
        client = Mock()
        image, mask = Image.new("RGB", (64, 64)), Image.new("L", (64, 64), 255)
        for task in ("generate", "edit", "remove", "outpaint"):
            with self.assertRaises(ValueError):
                cloud_images.render("bananaapi", KEY, task, "a lamp", (64, 64), image, mask, client)
        with self.assertRaises(ValueError):
            cloud_catalog.render({"id": "cloud:bananaapi:generate-3", "provider": "bananaapi"}, KEY, "edit", "a",
                                 (64, 64), image, mask, client)
        self.assertEqual(client.mock_calls, [])


class Words(unittest.TestCase):
    """The privacy line wherever Cloud services lists the providers: the Tk card, the Engine panel, the page."""

    def test_status_carries_what_each_new_provider_is_sent(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"BANANAAPI_API_KEY": KEY}):
            settings = CloudSettings(folder)
            rows = settings.status()["providers"]
            self.assertEqual(rows["bananaapi"]["sends"], "Sends only your prompt; never your picture.")
            self.assertEqual(rows["bananaapi"]["name"], "Banana API")
            self.assertNotIn("sends", rows["fal"])  # the others' rows are as they were
            settings.configure({"enabled": True, "providers": {"bananaapi": {"enabled": True}}})
            data = settings.model_status()
            self.assertNotIn(KEY, json.dumps(data))
        from roodini_photocraft import canvas_cloud, canvas_engine

        self.assertEqual(canvas_cloud._prerequisites(data, "bananaapi"),
                         "Generate only. Sends only your prompt; never your picture.")
        self.assertEqual(canvas_engine.ROLES["bananaapi"], "Render from words")

    def test_the_page_shows_the_line(self):
        page = (ROOT / "roodini_photocraft" / "static" / "index.html").read_text("utf-8")
        self.assertIn("if(p.sends){", page)
        self.assertIn("provider.sends", page)
        view = (ROOT / "roodini_photocraft" / "cloud_view.py").read_text("utf-8")
        self.assertIn('entry.get("sends")', view)


class Logged(logging.Handler):
    def __enter__(self):
        self.lines = []
        root = logging.getLogger()
        self.level_before = root.level
        root.addHandler(self)
        root.setLevel(logging.DEBUG)
        return self

    def __exit__(self, *exc):
        logging.getLogger().removeHandler(self)
        logging.getLogger().setLevel(self.level_before)

    def emit(self, record):
        self.lines.append(record.getMessage() + " " + str(record.args) + " " + str(record.exc_info))


class Job(unittest.TestCase):
    """A real Service and CloudSettings with picture sending allowed; only Banana API has a key."""

    SIZE = (320, 256)

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "" for _, env in PROVIDERS.values()}))
        stack.enter_context(patch.dict(os.environ, {"BANANAAPI_API_KEY": KEY}))
        self.server = Server(picture=png(size=(1376, 768)))
        self.wire = Wire(lambda *args: self.server(*args))
        stack.enter_context(patch.object(cloud_http.urllib.request, "build_opener", lambda *_a: self.wire))
        stack.enter_context(patch.object(urllib.request.OpenerDirector, "open", Mock(side_effect=OSError("network"))))
        stack.enter_context(patch.object(cloud_banana, "POLL", (0.01,)))
        svc = self.svc = Service.__new__(Service)
        svc._warm = Mock()
        svc._thread = None
        svc._operation_lock = threading.Lock()
        svc.cloud = CloudSettings(profile)
        svc.configure_cloud({"enabled": True, "allow_images": True, "allow_automatic": True,
                             "providers": {"bananaapi": {"enabled": True}}})
        svc.state = JobState(state="running")
        svc.layers = []
        svc.app = self.app = Mock()
        self.app.paths.temp = profile
        self.app.settings = SimpleNamespace(remote_fibo=True, hidden_models=[], fibo_source="studio")
        self.app.installed_models.return_value = []
        svc.bridge = self.bridge = Mock()
        self.image = PCImage(self.bridge, "test", 0)
        self.source = Image.new("RGBA", self.SIZE, "#b4b49c")
        ImageDraw.Draw(self.source).ellipse((84, 52, 236, 204), fill="#c41825")
        self.mask = Image.new("L", self.SIZE)
        self.mask.paste(255, (80, 48, 240, 208))
        self.bridge.active_image.return_value = self.image
        self.bridge._revision.return_value = 42
        self.bridge.history.return_value = ["Open"]
        self.bridge._read_snapshot.side_effect = lambda image: (self.source, self.mask)
        self.bridge._snapshot.side_effect = lambda image: PhotoCraftBridge._snapshot(self.bridge, image)
        self.bridge.finish.side_effect = self.finish
        self.bridge.selection_rect.return_value = Rect(80, 48, 160, 160)
        self.bridge.capture_selection.return_value = True
        self.local = PCLayer(None, "Local", Rect(0, 0, *self.SIZE), bytes(self.SIZE[0] * self.SIZE[1] * 4),
                             label="FIBO Edit")
        for name in ("_remove_auto", "_edit_auto", "_remove_with"):
            setattr(svc, name, Mock(return_value=[self.local]))
        svc._outpaint = Mock(return_value=None)

    def finish(self, image):
        self.bridge.history.return_value = ["Open", "OpenFill"]
        self.bridge._revision.return_value = 43

    def sent_no_picture(self):
        for call in self.wire.calls:
            self.assertTrue(call.url.startswith((BASE, RESULT)), call.url)
            if call.method == "POST":
                self.assertEqual(set(call.body), {"prompt", "resolution", "aspectRatio", "outputFormat"})
                self.assertNotIn(b"data:", call.raw)
                self.assertNotIn(b"base64", call.raw)
                self.assertLess(len(call.raw), 512)
            else:
                self.assertIsNone(call.raw)

    def test_generate_over_a_selection_sends_only_the_prompt(self):
        with Logged() as logged:
            self.svc._job(generate.KIND, {"model": generate.AUTO, "width": 0, "height": 0,
                                          "prompt": "A still life by a window."})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertTrue(self.wire.calls)
        self.sent_no_picture()
        self.bridge._read_snapshot.assert_not_called()  # the picture was never even read
        self.assertIn("Automatic used Banana API (Nano Banana 3), a paid service. It cost $0.04 (8 credits).",
                      self.svc.state.notices)
        self.assertNotIn(KEY, "\n".join(logged.lines) + json.dumps(self.svc.state.notices))

    def test_a_picked_model_generates_and_says_what_it_cost(self):
        self.bridge.active_image.return_value = None
        self.svc.cloud.set_model("cloud:bananaapi:generate-3", ["generate"])
        self.svc.start(generate.KIND, {"model": "cloud:bananaapi:generate-3", "ratio": "16:9", "megapixels": 1,
                                       "prompt": "A still life by a window.", "variations": 1, "seed": -1})
        self.svc._thread.join(10)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual(self.svc.state.message,
                         "Used Banana API (Nano Banana 3), a paid service. It cost $0.04 (8 credits).")
        self.sent_no_picture()

    def test_picture_tasks_never_reach_it(self):
        for request in ({"model": AUTO_EDIT, "prompt": "Replace the apple with a glass sculpture."},
                        {"remove": True, "removal": AUTO_REMOVAL, "cast": False}):
            self.svc._job("fill", dict(request))
            self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        self.assertEqual(self.wire.calls, [])
        self.svc._edit_auto.assert_called_once()
        self.svc._remove_auto.assert_called_once()
        self.assertIsNone(cloud_jobs._ready(self.svc, {"model": AUTO_EDIT}, -1, 1, images=True))
        with self.assertRaises(ValueError):
            self.svc.start("fill", {"model": "cloud:bananaapi:generate-3", "prompt": "a lamp", "variations": 1,
                                    "seed": -1})
        with self.assertRaises(ValueError):
            self.svc.start(generate.KIND, {"model": "cloud:bananaapi:generate-3", "prompt": "a lamp",
                                           "variations": 1, "seed": -1, "useReferences": True})
        self.assertEqual(self.wire.calls, [])


if __name__ == "__main__":
    unittest.main()
