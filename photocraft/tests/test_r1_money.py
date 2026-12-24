# SPDX-License-Identifier: Apache-2.0
"""Automatic asks before it spends money or sends the picture away (usability round 1, "money").

A separate switch, off unless the artist ticks it, lets Automatic use paid services; off, nothing leaves this
computer. Cloud models picked by hand work either way. Before a run that may go to a paid provider the tool's card
says so, and afterwards the result names who made it. No test here reaches the network: every way out is refused and
counted."""

import json
import os
import socket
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
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]

import key_ring  # noqa: E402, F401  (no test asks for real keys)
from roodini_photocraft import (  # noqa: E402
    canvas_cloud,
    cloud_advice,
    cloud_catalog,
    cloud_http,
    cloud_images,
    cloud_jobs,
    generate,
    web,
)
from roodini_photocraft.bridge import PCImage, PCLayer, PhotoCraftBridge  # noqa: E402
from roodini_photocraft.canvas_work import CanvasRequest  # noqa: E402
from roodini_photocraft.cloud_settings import PROVIDERS, CloudSettings  # noqa: E402
from roodini_photocraft.removal_advice import AUTO  # noqa: E402
from roodini_photocraft.service import AUTO_EDIT, AUTO_REMOVAL, JobState, Service, selection_share  # noqa: E402

from roodini.geometry import Rect  # noqa: E402
from roodini.remote_models import FLUX3_KLEIN_ID  # noqa: E402

SIZE = (320, 256)
BOX = (80, 48, 240, 208)  # 31% of the picture: an Edit or a removal this large went to a provider
EDIT = {"model": AUTO_EDIT, "prompt": "Replace the apple with a glass sculpture."}
REMOVE = {"remove": True, "removal": AUTO_REMOVAL, "cast": False}
GENERATE = {"model": generate.AUTO, "width": 320, "height": 256, "prompt": "A still life by a window."}
HOSTS = {host: provider for provider, host in cloud_http.HOSTS.items()}
WORDS = "Only your words are sent."


class Wire:
    """Every way out of this computer, refused and counted: the cloud client, the HTTPS opener and sockets."""

    def __init__(self, stack):
        self.clients, self.requests = [], []
        real = cloud_http.Client.__init__
        wire = self

        def client(instance, provider, *args, **kwargs):
            wire.clients.append(provider)
            real(instance, provider, *args, **kwargs)

        def opened(_director, request, *args, **kwargs):
            wire.requests.append(getattr(request, "full_url", str(request)))
            raise urllib.error.URLError("no network in tests")

        def connect(*args, **kwargs):
            wire.requests.append("socket")
            raise OSError("no network in tests")

        stack.enter_context(patch.object(cloud_http.Client, "__init__", client))
        stack.enter_context(patch.object(urllib.request.OpenerDirector, "open", opened))
        stack.enter_context(patch.object(socket.socket, "connect", connect))
        stack.enter_context(patch.object(socket, "create_connection", connect))

    @property
    def sent(self):
        return [*self.clients, *self.requests]

    def hosts(self):
        return [HOSTS.get(url.split("/")[2], url) for url in self.requests if url.startswith("https://")]


class Studio(unittest.TestCase):
    """A real Service and CloudSettings with the artist's kind of profile: cloud services on, picture sending allowed
    and keys for all five providers, saved before the Automatic switch existed. The editor and the local engines are
    in memory."""

    def build(self, *, automatic=None, providers=tuple(PROVIDERS), images=True):
        if getattr(self, "stack", None) is not None:
            self.stack.close()  # one studio at a time: the previous one's patches and profile go first
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "test-only" for _, env in PROVIDERS.values()}))
        saved = {"enabled": True, "allow_images": images, "providers": {p: {"enabled": True} for p in providers}}
        (profile / "cloud-services.json").write_text(json.dumps(saved), "utf-8")
        if automatic is not None:  # the switch has a file of its own
            (profile / "cloud-automatic.json").write_text(json.dumps({"allow_automatic": automatic}), "utf-8")
        self.wire = Wire(stack)
        svc = self.svc = Service.__new__(Service)
        svc._warm = svc._thread = None
        svc._operation_lock = threading.Lock()
        svc.cloud = CloudSettings(profile)
        svc.state = JobState(state="running")
        svc.layers = []
        svc.app = self.app = Mock()
        self.app.paths.temp = profile
        self.app.settings = SimpleNamespace(remote_fibo=True, hidden_models=[], fibo_source="studio")
        self.app.installed_models.return_value = [SimpleNamespace(id=FLUX3_KLEIN_ID)]
        svc.bridge = self.bridge = Mock()
        self.image = PCImage(self.bridge, "test", 0)
        self.source = Image.new("RGBA", SIZE, "#b4b49c")
        ImageDraw.Draw(self.source).ellipse((84, 52, 236, 204), fill="#c41825")
        self.mask = Image.new("L", SIZE)
        self.mask.paste(255, BOX)
        self.bridge.active_image.return_value = self.image
        self.bridge._revision.return_value = 42
        self.bridge.history.return_value = ["Open"]
        self.bridge._read_snapshot.side_effect = lambda image: (self.source, self.mask)
        self.bridge._snapshot.side_effect = lambda image: PhotoCraftBridge._snapshot(self.bridge, image)
        self.bridge.finish.side_effect = self.finish
        self.bridge.selection_rect.return_value = Rect(BOX[0], BOX[1], BOX[2] - BOX[0], BOX[3] - BOX[1])
        self.bridge.capture_selection.return_value = True
        self.local = PCLayer(None, "Local", Rect(0, 0, *SIZE), bytes(SIZE[0] * SIZE[1] * 4), label="FIBO Edit")
        for name in ("_remove_auto", "_edit_auto", "_remove_with"):
            setattr(svc, name, Mock(return_value=[self.local]))
        svc._outpaint = Mock(return_value=None)  # an ordinary selection is no outpaint
        self.app.generative_fill.return_value = [self.local]
        self.app.generative_expand.return_value = [self.local]
        return svc

    def finish(self, image):
        self.bridge.history.return_value = ["Open", "OpenFill"]
        self.bridge._revision.return_value = 43

    def job(self, kind, request):
        self.svc._job(kind, dict(request))
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)

    # Each Automatic run that went to a provider before the switch existed: one picture, a large selection. The
    # Expand tool never did, and is here to show it still does not. Each returns the local way that made the result.

    def generate_new_picture(self):
        self.bridge.active_image.return_value = None
        self.job(generate.KIND, GENERATE)
        return self.app.text_to_image

    def generate_on_a_layer(self):
        self.job(generate.KIND, dict(GENERATE, width=0, height=0))
        return self.app.text_to_image

    def edit(self):
        self.job("fill", EDIT)
        return self.svc._edit_auto

    def edit_empty_border(self):
        self.mask = Image.new("L", SIZE)
        self.mask.paste(255, (256, 0, 320, 256))
        self.source.paste((255, 255, 255, 255), (256, 0, 320, 256))
        self.svc._outpaint.return_value = [self.local]
        self.job("fill", dict(EDIT, prompt="A sandy beach continues to the right."))
        return self.svc._outpaint

    def remove(self):
        self.job("fill", REMOVE)
        return self.svc._remove_auto

    def remove_with_its_shadow(self):
        wider = self.mask.copy()
        wider.paste(255, (220, 136, 300, 230))
        self.svc._take_cast_along = Mock(side_effect=lambda image, *args: setattr(image, "widened", wider))
        self.svc._take_rim_along = Mock()
        self.job("fill", dict(REMOVE, cast=True))
        return self.svc._remove_auto

    def expand_on_the_canvas(self):
        def plan(draft, *args, **kwargs):   # kwargs: the Expand tool's both views and + More's first (round 3)
            draft.pending = [self.local]
            return [self.local]

        self.svc._outpaint_model = Mock(return_value=FLUX3_KLEIN_ID)
        self.svc._outpaint.side_effect = plan
        request = CanvasRequest(margins=(0, 0, 64, 0))
        self.job("fill", {"model": AUTO_EDIT, "prompt": "outpaint", "_canvas_request": request})
        return self.svc._outpaint

    def expand_panel(self):
        self.job("expand", {"model": "active", "prompt": "", "left": 0, "top": 0, "right": 64, "bottom": 0})
        return self.app.generative_expand

    RUNS = (("generate a new picture", generate_new_picture, True), ("generate on a layer", generate_on_a_layer, True),
            ("edit", edit, True), ("edit an empty border", edit_empty_border, True), ("remove", remove, True),
            ("remove with its shadow", remove_with_its_shadow, True),
            ("expand on the canvas", expand_on_the_canvas, False), ("expand panel", expand_panel, False))


class NothingLeavesWithoutTheSwitch(Studio):
    def test_the_artists_profile_reads_the_new_switch_as_off(self):
        self.build()
        status = self.svc.cloud.status()
        self.assertEqual((status["enabled"], status["allow_images"], status["allow_automatic"]), (True, True, False))
        self.assertTrue(all(row["configured"] and row["enabled"] for row in status["providers"].values()))
        self.assertEqual(self.svc.cloud.snapshot(True, automatic=True)[1], {})
        self.assertEqual(self.svc.cloud.automatic(True), ())
        self.assertEqual(set(self.svc.cloud.snapshot(True)[1]), set(PROVIDERS))  # hand-picked models keep their keys

    def test_automatic_makes_no_outbound_call_without_its_switch(self):
        for name, run, _went_out in self.RUNS:
            with self.subTest(name):
                self.build()
                made_here = run(self)
                self.assertEqual(self.wire.sent, [])
                made_here.assert_called_once()
                self.assertFalse(any("paid" in notice for notice in self.svc.state.notices), self.svc.state.notices)

    def test_ticked_off_again_nothing_goes_out(self):
        for name, run, _went_out in self.RUNS:
            with self.subTest(name):
                self.build(automatic=True)
                self.svc.configure_cloud({"allow_automatic": False})
                run(self).assert_called_once()
                self.assertEqual(self.wire.sent, [])

    def test_the_guard_sees_the_runs_that_go_out_with_the_switch_on(self):
        """Without this the tests above could pass by watching the wrong door."""
        for name, run, went_out in self.RUNS:
            with self.subTest(name):
                self.build(automatic=True)
                run(self).assert_called_once()  # the provider is offline here, so the local way still makes it
                self.assertEqual(bool(self.wire.clients), went_out)
                self.assertEqual(len(self.wire.requests), len(self.wire.clients))
                self.assertTrue(set(self.wire.hosts()) <= set(PROVIDERS), self.wire.requests)

    def test_without_an_adviser_the_first_request_goes_to_a_renderer(self):
        self.build(automatic=True, providers=("fal",))
        self.remove()
        self.assertEqual(self.wire.hosts(), ["fal"])
        self.assertIn("fal.ai unavailable.", " ".join(self.svc.state.notices))

    def test_cloud_models_picked_by_hand_still_work(self):
        self.build()
        self.svc._warm = Mock()
        row = next(r for r in cloud_catalog.builtin() if r["name"] == "GPT Image 2.5 Sunburst")
        self.svc.cloud.set_model(row["id"], row["tasks"])
        repaired = Image.new("RGB", SIZE, "#4182c8")
        with patch.object(cloud_catalog, "render", return_value=repaired) as render:
            self.svc.start("fill", dict(EDIT, model=row["id"], variations=1, seed=-1))
            self.svc._thread.join(5)
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        render.assert_called_once()
        (layer,) = self.svc.layers
        self.assertEqual(layer.label, "OpenAI · GPT Image 2.5 Sunburst · paid")
        self.assertEqual(self.wire.clients, ["openai"])
        self.assertEqual(self.wire.requests, [])
        self.assertIn("Used OpenAI (GPT Image 2.5 Sunburst), a paid service.", self.svc.state.notices)


class AfterTheRun(Studio):
    def test_an_automatic_edit_names_the_provider_and_that_it_was_paid(self):
        self.build(automatic=True, providers=("openai",))
        with patch.object(cloud_images, "render", return_value=Image.new("RGB", SIZE, "#4182c8")):
            self.job("fill", EDIT)
        (layer,) = self.svc.layers
        self.assertEqual(layer.label, "Made by OpenAI · paid")
        self.assertEqual(layer.name, "Edit (OpenAI)")
        self.assertEqual(self.svc.state.variation_labels, ["Made by OpenAI · paid"])
        self.assertIn("Automatic used OpenAI (GPT Image 2.5 Sunburst), a paid service.", self.svc.state.notices)
        self.assertEqual((self.wire.clients, self.wire.requests), (["openai"], []))

    def test_an_automatic_removal_names_the_provider_and_that_it_was_paid(self):
        self.build(automatic=True, providers=("fal",))
        clean = Image.new("RGB", SIZE, "#b4b49c")
        with patch.object(cloud_images, "render", return_value=clean):
            self.job("fill", REMOVE)
        self.assertEqual([layer.label for layer in self.svc.layers], ["Made by fal.ai · paid"])
        self.assertEqual(self.svc.state.message, "Automatic used fal.ai (FLUX.1 Fill Pro), a paid service.")

    def test_after_generate_the_notice_is_the_closing_message(self):
        """Generate has no results card: the Canvas shows a closing message that is also a notice (canvas_bar)."""
        self.build(automatic=True, providers=("fal",))
        self.bridge.active_image.return_value = None
        with patch.object(cloud_images, "render", return_value=Image.new("RGB", SIZE, "#4182c8")):
            self.job(generate.KIND, GENERATE)
        text = "Automatic used fal.ai (FLUX.2 Pro), a paid service."
        self.assertEqual(self.svc.state.message, text)
        self.assertIn(text, self.svc.state.notices)
        self.assertEqual(self.bridge.new_image_from_pngs.call_args.args[1], "Generate (fal.ai)")

    def test_a_local_result_keeps_its_own_label(self):
        self.build()
        self.edit()
        self.assertEqual([layer.label for layer in self.svc.layers], ["FIBO Edit"])
        self.assertNotIn("paid", self.svc.state.message)


class Prediction(Studio):
    """What the card says beforehand covers every provider the run then asks: it may name one that is not asked,
    never leave one out."""

    def asked(self, run):
        asked = []
        real = cloud_jobs._Session._client

        def client(session, provider, advice=False):
            asked.append(provider)
            return real(session, provider, advice)

        def advise(provider, key, task, prompt, candidates, preferred, client):
            # Choose the last provider offered, so a renderer other than the preferred one is asked as well.
            return [name for name in candidates if name in PROVIDERS][-1] if len(candidates) > 1 else preferred

        picture = Image.new("RGB", SIZE, "#4182c8")
        with patch.object(cloud_jobs._Session, "_client", client), \
                patch.object(cloud_advice, "advise", side_effect=advise), \
                patch.object(cloud_advice, "generate", return_value=picture), \
                patch.object(cloud_images, "render", side_effect=lambda *args: picture.resize(args[4])):
            run(self)
        return asked

    def said(self, task, prompt, *, wider=False, size=SIZE):
        bounds = self.mask.getbbox()
        pc = {"document": {"width": size[0], "height": size[1]},
              "selection": [bounds[0], bounds[1], bounds[2] - bounds[0], bounds[3] - bounds[1]]}
        keys = dict.fromkeys(self.svc.cloud.automatic(task != "generate"), "")
        local = cloud_jobs.cloud_route.local_models([FLUX3_KLEIN_ID])
        return cloud_jobs.automatic_providers(keys, task, prompt, size, share=selection_share(pc), local=local,
                                              edge=task == "edit" and canvas_cloud._rim(pc), wider=wider)

    def test_every_provider_a_run_asks_was_named_first(self):
        cases = (
            ("edit", EDIT["prompt"], Studio.edit, {}),
            ("edit", "A sandy beach continues to the right.", Studio.edit_empty_border, {}),
            ("remove", "", Studio.remove, {}),
            ("remove", "", Studio.remove_with_its_shadow, {"wider": True}),
            ("generate", GENERATE["prompt"], Studio.generate_new_picture, {}),
        )
        for providers in (tuple(PROVIDERS), ("openai", "fal"), ("fal",), ("anthropic", "openai")):
            for task, prompt, run, facts in cases:
                with self.subTest(task=task, run=run.__name__, providers=providers):
                    self.build(automatic=True, providers=providers)
                    if run is Studio.edit_empty_border:
                        self.mask = Image.new("L", SIZE)
                        self.mask.paste(255, (256, 0, 320, 256))
                    said = self.said(task, prompt, **facts)
                    self.build(automatic=True, providers=providers)
                    asked = self.asked(run)
                    self.assertTrue(set(asked) <= set(said), (asked, said))
                    if providers == ("fal",) and task != "generate":
                        self.assertEqual(asked, ["fal"])

    def test_a_shadow_can_carry_a_small_selection_to_a_provider(self):
        """The shadow step may add three times the selection, so a removal under the share can still be sent."""
        self.build(automatic=True, providers=("fal",))
        self.mask = Image.new("L", SIZE)
        self.mask.paste(255, (150, 100, 210, 155))  # 4% of the picture: on its own it stays here
        self.assertEqual(self.said("remove", ""), ())
        self.assertEqual(self.said("remove", "", wider=True), ("fal",))
        wider = self.mask.copy()
        wider.paste(255, (120, 155, 300, 210))  # with its long shadow, 16%
        self.svc._take_cast_along = Mock(side_effect=lambda image, *args: setattr(image, "widened", wider))
        self.svc._take_rim_along = Mock()
        self.assertEqual(self.asked(lambda case: case.job("fill", dict(REMOVE, cast=True))), ["fal"])

    def test_runs_that_stay_here_are_not_named(self):
        self.build(automatic=True, providers=("fal", "openai"))
        self.assertEqual(self.said("edit", "Change the red on the bag to green and the green to red."), ())
        self.assertEqual(self.said("edit", ""), ())
        self.assertEqual(self.said("generate", ""), ())
        self.mask = Image.new("L", SIZE)
        self.mask.paste(255, (150, 100, 152, 102))  # 0.005%: the measured local paths keep it
        self.assertEqual(self.said("edit", EDIT["prompt"]), ())
        self.assertEqual(self.said("remove", "", wider=True), ())
        keys = ("fal",)
        self.assertEqual(cloud_jobs.automatic_providers(keys, "remove", "", (4000, 4000), share=0.5), ("fal",))
        self.assertEqual(cloud_jobs.automatic_providers(keys, "remove", "", (6000, 4000), share=0.5), ())  # 24 MP
        self.assertEqual(cloud_jobs.automatic_providers(keys, "generate", "A boat.", (4000, 1000)), ())  # 4:1
        self.assertEqual(cloud_jobs.automatic_providers((), "generate", "A boat."), ())


def fake_bar(cloud, model, *, count=1, layers=(), advice=None, scene=AUTO, cast=True, ids=None):
    """The few things the line before a run reads from the bar."""
    return SimpleNamespace(
        service=SimpleNamespace(cloud=cloud, layers=list(layers)), _model=lambda: model,
        variation_count=lambda mode: 1 if mode == "remove" else count, _model_ids=ids or {},
        _advice=advice or {"status": "ready", "method": AUTO_REMOVAL}, remove_scene=scene,
        remove_cast=SimpleNamespace(get=lambda: cast))


class LineBeforeTheRun(unittest.TestCase):
    """Decided from the settings and the editor's facts alone: the line never asks the network or reads pixels."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "test-only" for _, env in PROVIDERS.values()}))
        self.wire = Wire(stack)
        self.cloud = CloudSettings(self.profile)
        self.cloud.configure({"enabled": True, "allow_images": True, "providers": {"fal": {"enabled": True}}})
        self.pc = {"document": {"width": 2000, "height": 1500}, "selection": [100, 100, 900, 700]}  # 21%

    def line(self, mode, model, prompt="A boat on a lake.", values=None, **bar):
        return canvas_cloud.paid_line(fake_bar(self.cloud, model, **bar), mode, self.pc, prompt=prompt,
                                      size=(1024, 1024), values=values or {})

    def tearDown(self):
        self.assertEqual(self.wire.sent, [])

    def test_with_the_switch_off_automatic_shows_no_line(self):
        for mode, model in (("generate", generate.AUTO), ("fill", AUTO_EDIT), ("remove", "")):
            self.assertEqual(self.line(mode, model), "")

    def test_with_the_switch_on_the_line_names_the_provider_and_what_is_sent(self):
        self.cloud.configure({"allow_automatic": True})
        self.assertEqual(self.line("generate", generate.AUTO), "This may use fal.ai (paid). " + WORDS)
        self.assertEqual(self.line("fill", AUTO_EDIT), "This may use fal.ai (paid) and send the whole picture.")
        self.assertEqual(self.line("remove", ""), "This may use fal.ai (paid) and send the whole picture.")
        bar = fake_bar(self.cloud, "")
        self.assertEqual(canvas_cloud.paid_line(bar, "remove", self.pc, short=True),
                         "May use fal.ai (paid) · sends the whole picture")

    def test_an_adviser_is_named_first_and_gets_only_words(self):
        self.cloud.configure({"allow_automatic": True, "providers": {"anthropic": {"enabled": True}}})
        self.assertEqual(self.line("fill", AUTO_EDIT),
                         "This may use Anthropic or fal.ai (paid) and send the whole picture.")
        self.assertEqual(self.line("generate", generate.AUTO), "This may use Anthropic or fal.ai (paid). " + WORDS)
        self.assertEqual(self.line("remove", ""), "This may use fal.ai (paid) and send the whole picture.")

    def test_without_picture_sending_only_generate_may_go_out(self):
        self.cloud.configure({"allow_automatic": True, "allow_images": False})
        self.assertEqual(self.line("generate", generate.AUTO), "This may use fal.ai (paid). " + WORDS)
        self.assertEqual(self.line("fill", AUTO_EDIT), "")
        self.assertEqual(self.line("remove", ""), "")

    def test_runs_automatic_keeps_on_this_computer_show_no_line(self):
        self.cloud.configure({"allow_automatic": True})
        self.assertEqual(self.line("generate", generate.AUTO, count=2), "")
        self.assertEqual(self.line("fill", AUTO_EDIT, count=3), "")
        self.assertEqual(self.line("generate", generate.AUTO, values={"seed": 42}), "")
        self.assertEqual(self.line("fill", AUTO_EDIT, values={"negative": "fog"}), "")
        self.assertEqual(self.line("fill", AUTO_EDIT, values={"strength": 0.4}), "")
        self.assertEqual(self.line("fill", AUTO_EDIT, layers=[object()]), "")  # + More stays here
        self.assertEqual(self.line("remove", "", layers=[object()]), "")
        self.assertEqual(self.line("remove", "", advice={"status": "ready", "method": "lama-big"}), "")
        self.assertEqual(self.line("remove", "", scene=""), "")
        self.assertEqual(self.line("expand", AUTO_EDIT), "")
        self.assertEqual(self.line("fill", "fibo-edit"), "")  # a local model picked by hand
        self.assertEqual(self.line("generate", generate.AUTO, prompt=""), "")
        bar = fake_bar(self.cloud, generate.AUTO)
        self.assertEqual(canvas_cloud.paid_line(bar, "generate", self.pc, prompt="A boat.", references=True), "")

    def test_a_small_removal_is_named_only_while_its_shadow_may_grow_it(self):
        self.cloud.configure({"allow_automatic": True})
        self.pc["selection"] = [100, 100, 300, 300]  # 3% of the picture
        self.assertEqual(self.line("remove", "", cast=False), "")
        self.assertEqual(self.line("remove", "", cast=True), "This may use fal.ai (paid) and send the whole picture.")
        self.pc["selection"] = [100, 100, 100, 100]  # 0.3%
        self.assertEqual(self.line("remove", "", cast=True), "")

    def test_a_cloud_model_picked_by_hand_always_shows_its_line(self):
        model = "cloud:openai:gpt-image-2.5-sunburst"
        self.assertEqual(self.line("generate", model, count=4), "This uses OpenAI (paid). " + WORDS)
        self.assertEqual(self.line("fill", model), "This uses OpenAI (paid) and sends the whole picture.")
        self.assertEqual(self.line("expand", model), "This uses OpenAI (paid) and sends the whole picture.")
        self.assertEqual(canvas_cloud.paid_line(fake_bar(self.cloud, model), "remove", self.pc, short=True),
                         "Uses OpenAI (paid) · sends the whole picture")

    def test_saved_keys_are_read_once_per_settings_change(self):
        self.cloud.configure({"allow_automatic": True})
        bar = fake_bar(self.cloud, AUTO_EDIT)
        with patch.object(self.cloud, "automatic", wraps=self.cloud.automatic) as names:
            for _ in range(5):
                canvas_cloud.paid_line(bar, "fill", self.pc, prompt="A boat.")
            self.assertEqual(names.call_count, 1)
            self.cloud.configure({"providers": {"openai": {"enabled": True}}})
            # Without an adviser Automatic asks only its first choice, so only that one is named.
            self.assertEqual(canvas_cloud.paid_line(bar, "fill", self.pc, prompt="A boat."),
                             "This may use OpenAI (paid) and send the whole picture.")
            self.assertEqual(names.call_count, 2)
        self.assertNotIn("test-only", repr(vars(bar)))


class SwitchStorage(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "test-only" for _, env in PROVIDERS.values()}))
        self.path = self.profile / "cloud-services.json"

    def test_saved_with_the_other_cloud_settings_and_read_back(self):
        cloud = CloudSettings(self.profile)
        self.assertFalse(cloud.status()["allow_automatic"])
        cloud.configure({"enabled": True, "providers": {"openai": {"enabled": True}}})
        self.assertNotIn("allow_automatic", json.loads(self.path.read_text("utf-8")))
        cloud.configure({"allow_automatic": True})
        self.assertNotIn("allow_automatic", json.loads(self.path.read_text("utf-8")))
        own = self.profile / "cloud-automatic.json"
        self.assertIs(json.loads(own.read_text("utf-8"))["allow_automatic"], True)
        again = CloudSettings(self.profile)
        self.assertTrue(again.status()["allow_automatic"])
        self.assertEqual(again.automatic(), ("openai",))
        self.assertEqual(again.snapshot(automatic=True)[1], {"openai": "test-only"})
        self.assertNotIn("test-only", repr(again.status()) + repr(again.automatic()))

    def test_ticked_off_it_leaves_the_file_as_older_versions_read_it(self):
        cloud = CloudSettings(self.profile)
        cloud.configure({"enabled": True, "allow_automatic": True})
        cloud.configure({"allow_automatic": False})
        self.assertFalse((self.profile / "cloud-automatic.json").exists())
        self.assertNotIn("allow_automatic", json.loads(self.path.read_text("utf-8")))
        self.assertFalse(CloudSettings(self.profile).status()["allow_automatic"])
        self.assertTrue(CloudSettings(self.profile).status()["enabled"])

    def test_the_switch_must_be_on_or_off(self):
        cloud = CloudSettings(self.profile)
        with self.assertRaises(ValueError):
            cloud.configure({"allow_automatic": "yes"})
        self.path.write_text(json.dumps({"enabled": True, "allow_automatic": 1}), "utf-8")
        self.assertEqual(CloudSettings(self.profile).status()["enabled"], False)  # a damaged file turns it all off

    def test_ticked_on_the_settings_file_still_reads_in_older_versions(self):
        # 0.44.3 refuses any field it does not know and then treats cloud as off with no saved keys.
        cloud = CloudSettings(self.profile)
        cloud.configure({"enabled": True, "allow_images": True, "allow_automatic": True,
                         "providers": {"fal": {"enabled": True}}})
        data = json.loads(self.path.read_text("utf-8"))
        self.assertLessEqual(set(data), {"enabled", "allow_images", "providers"})
        self.assertTrue(CloudSettings(self.profile).status()["allow_automatic"])

    def test_a_damaged_or_foreign_switch_file_means_off(self):
        CloudSettings(self.profile).configure({"enabled": True})
        own = self.profile / "cloud-automatic.json"
        for body in ("{", "[]", '{"allow_automatic": 1}', '{"allow_automatic": "true"}'):
            own.write_text(body, "utf-8")
            self.assertFalse(CloudSettings(self.profile).status()["allow_automatic"], body)
        # Only its own file counts: the switch written into the shared file by hand is ignored.
        self.path.write_text(json.dumps({"enabled": True, "allow_automatic": True}), "utf-8")
        own.unlink()
        self.assertFalse(CloudSettings(self.profile).status()["allow_automatic"])

    def test_the_master_switch_still_rules(self):
        cloud = CloudSettings(self.profile)
        cloud.configure({"allow_automatic": True, "providers": {"fal": {"enabled": True}}})
        self.assertEqual(cloud.automatic(), ())
        cloud.configure({"enabled": True})
        self.assertEqual(cloud.automatic(), ("fal",))
        self.assertEqual(cloud.automatic(images=True), ())


class BrowserCompanion(unittest.TestCase):
    def status(self, **extra):
        return {"enabled": True, "allow_images": True, "can_save": True, **extra,
                "providers": {"fal": {"name": "fal.ai", "env": "FAL_KEY", "configured": True, "enabled": True,
                                      "source": "environment"}}}

    def test_the_page_gets_the_switch_and_can_set_it(self):
        service = SimpleNamespace(app=object(), cloud_status=Mock(return_value=self.status()),
                                  configure_cloud=Mock(return_value=self.status(allow_automatic=True)))
        api = web.Api(service)
        self.assertIs(api.cloud()["allow_automatic"], False)  # an older service without the switch reads as off
        self.assertIs(api.cloud({"allow_automatic": True})["allow_automatic"], True)
        service.configure_cloud.assert_called_once_with({"allow_automatic": True})

    def test_the_page_has_the_same_switch(self):
        page = (web.STATIC / "index.html").read_text("utf8")
        self.assertIn('id="cloud-automatic"', page)
        self.assertIn("Let Automatic use paid services", page)
        self.assertIn("send({allow_automatic:automatic.checked})", page)


try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Canvas cards need Tk
    tk = None

if tk is not None:
    if __package__:
        from . import test_canvas_bar as canvas
    else:
        import test_canvas_bar as canvas

    from roodini_photocraft import canvas_bar, canvas_results, cloud_settings, cloud_view, edit_plan, ui
    from roodini_photocraft import canvas_engine as ce

    def widgets(parent, kind=None):
        for child in parent.winfo_children():
            if kind is None or isinstance(child, kind):
                yield child
            yield from widgets(child, kind)

    class CloudCard(unittest.TestCase):
        """The Cloud services card: one more tick, saved with the others."""

        def setUp(self):
            try:
                self.root = tk.Tk()
            except tk.TclError as exc:
                raise unittest.SkipTest("Tk needs a display") from exc
            self.root.withdraw()
            self.addCleanup(self.dispose)
            bar = Mock()
            bar.fonts = ui.fonts(self.root)
            self.service = bar.service
            fal = {"name": "fal.ai", "enabled": True, "source": "environment", "configured": True, "env": "FAL_KEY"}
            self.data = {"enabled": True, "allow_images": True, "can_save": True, "providers": {"fal": fal}}
            self.service.cloud_status.return_value = self.data
            ws = SimpleNamespace(mode="fill", width=1920, height=1080, notice=Mock(), panel=Mock())
            self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root, bg=ce.cw.BG), ws=ws, close=Mock())
            self.card.body.pack()

        def dispose(self):
            self.root.update_idletasks()
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
            ui._cache.clear()
            ui.FONTS = None
            self.root.destroy()

        def find(self, text, kind):
            return next(w for w in widgets(self.card.body, kind) if w.cget("text").strip() == text)

        def ticked(self, box):
            return self.root.getboolean(self.root.getvar(box.cget("variable")))

        def test_off_until_ticked_and_saved_on_the_same_path(self):
            ce.cloud(self.card)
            box = self.find(ce.AUTOMATIC, tk.Checkbutton)
            self.assertFalse(self.ticked(box))
            self.find("When off, Automatic stays on your computers.", tk.Label)
            self.root.update_idletasks()
            self.assertLessEqual(self.card.body.winfo_reqheight(), 590)
            box.invoke()
            self.service.configure_cloud.assert_not_called()
            self.find("Save settings", tk.Button).invoke()
            self.service.configure_cloud.assert_called_once_with({"allow_automatic": True})
            self.card.ws.notice.assert_called_once_with("Cloud settings saved.")

        def test_shown_ticked_once_allowed_and_cleared_by_local_engines_only(self):
            self.data["allow_automatic"] = True
            ce.cloud(self.card)
            box = self.find(ce.AUTOMATIC, tk.Checkbutton)
            self.assertTrue(self.ticked(box))
            self.find("Your computers only", tk.Button).invoke()
            self.find("Save settings", tk.Button).invoke()
            self.service.configure_cloud.assert_called_once_with(
                {"enabled": False, "allow_images": False, "allow_automatic": False})

        def test_the_older_engine_panel_has_the_switch_too(self):
            service = SimpleNamespace(cloud_status=Mock(return_value=dict(self.data)),
                                      configure_cloud=Mock(return_value=dict(self.data, allow_automatic=True)))
            view = cloud_view.CloudView(self.root, service)
            self.assertFalse(view.allow_automatic.get())
            self.assertIn("Automatic stays on your computers.", cloud_view.summary(self.data))
            view.save({"allow_automatic": True})
            service.configure_cloud.assert_called_once_with({"allow_automatic": True})
            self.assertTrue(view.allow_automatic.get())
            self.assertNotIn("Automatic stays", view.status.cget("text"))
            view.destroy()

    class CanvasLines(unittest.TestCase):
        """The real Canvas cards and toolbars over a mock job service, with a real cloud profile."""

        def setUp(self):
            self.fixture = canvas.CanvasTests()
            self.addCleanup(self.fixture.doCleanups)
            self.fixture.setUp()
            self.bar, self.ws, self.service = self.fixture.bar, self.fixture.canvas, self.fixture.service
            self.profile = self.service.app.paths.config.parent.parent
            keys = patch.object(cloud_settings, "_key", return_value=("fake", "environment"))
            keys.start()
            self.addCleanup(keys.stop)
            self.cloud = self.service.cloud = CloudSettings(self.profile)
            self.cloud.configure({"enabled": True, "allow_images": True, "providers": {"fal": {"enabled": True}}})
            # Automatic leads the Generate and Edit menus when the models installed here give it a real choice.
            for module in (generate, edit_plan):
                offered = patch.object(module, "offered", return_value=True)
                offered.start()
                self.addCleanup(offered.stop)
            self.bar.prefs["generateModel"] = generate.AUTO
            self.bar.refresher.get()["models"].update(txt2img=[("klein", "FLUX Klein")], fill=[("fibo", "FIBO")])
            self.errors = []
            self.bar.root.report_callback_exception = lambda kind, value, tb: self.errors.append(value)

        def tearDown(self):
            self.assertEqual(self.errors, [])
            del self.bar, self.ws, self.service

        def status(self):
            """The card's line under the run button, if it is shown."""
            line = [w for w in widgets(self.ws.main.body, tk.Label) if w.cget("fg") in (canvas_cloud.PAID,)]
            return line[0].cget("text") if line and line[0].winfo_manager() and line[0].master.winfo_manager() else ""

        def open(self, mode, prompt, model):
            self.ws.navigate(mode)
            self.bar._update()
            self.bar._model_picked(next(n for n, i in self.bar._model_ids.items() if i == model))
            self.ws.drafts[mode].set(prompt)
            self.ws.sync()

        def test_generate_and_edit_cards_say_it_before_the_run(self):
            self.bar.pick_variations(1)
            self.open("generate", "A boat on a lake.", generate.AUTO)
            self.assertEqual(self.status(), "")  # the switch is off
            self.cloud.configure({"allow_automatic": True})
            self.ws.sync()
            self.assertEqual(self.status(), "This may use fal.ai (paid). " + WORDS)
            self.bar.pick_variations(2)
            self.ws.sync()
            self.assertEqual(self.status(), "")
            self.bar.pick_variations(1)
            self.open("fill", "Replace the boat with a swan.", AUTO_EDIT)
            self.assertEqual(self.status(), "This may use fal.ai (paid) and send the whole picture.")
            self.ws.drafts["fill"].set("Make the boat red")
            self.ws.sync()
            self.assertEqual(self.status(), "")
            self.service.start.assert_not_called()

        def test_the_remove_toolbar_says_it_before_the_run(self):
            self.cloud.configure({"allow_automatic": True})
            self.bar.refresher.get()["models"]["remove"] = [("lama-big", "Big-LaMa")]
            self.service.removal_advice.return_value = {
                "status": "ready", "method": AUTO_REMOVAL, "displayMethod": "lama-big", "key": "sel",
                "source": "test", "tip": "Automatic compares repairs."}
            self.fixture.pc["selection"] = [100, 100, 1200, 900]  # 36% of the picture
            self.ws.navigate("remove")
            self.ws._method(AUTO)
            self.bar._update()
            self.ws.sync()
            display = canvas_bar.describe(self.bar, self.fixture.pc, self.ws.pixels, False)
            self.assertEqual(display.count, "May use fal.ai (paid) · sends the whole picture")
            who = "This may use fal.ai (paid) and send the whole picture."
            self.assertEqual(display.explanation, who + " Click to change the method.")
            for tip in (display.method_tip, display.go_tip):
                self.assertTrue(tip.endswith(who), tip)
            self.cloud.configure({"allow_automatic": False})
            display = canvas_bar.describe(self.bar, self.fixture.pc, self.ws.pixels, False)
            self.assertNotIn("paid", display.count + display.explanation + display.method_tip + display.go_tip)

        def test_after_generate_the_canvas_shows_who_made_the_picture(self):
            text = "Automatic used fal.ai (FLUX.2 Pro), a paid service."
            self.service.state.snapshot.return_value = {"state": "done", "kind": "generate", "message": text,
                                                        "notices": [text], "variationSet": 7, "variations": []}
            self.ws.sync()
            # Round 2 (#15): on the Generate card's line, which stays, instead of a toast that goes.
            self.assertEqual((self.ws.told["text"], self.ws.told["tool"]), (text, "generate"))

    class ResultTitle(unittest.TestCase):
        def setUp(self):
            try:
                self.root = tk.Tk()
            except tk.TclError as exc:
                raise unittest.SkipTest("Tk needs a display") from exc
            self.root.withdraw()
            self.addCleanup(self.dispose)
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            service = self.service = Mock()
            service.busy.return_value = False
            service._choice_kind = "fill"
            service.state = JobState(state="done", kind="fill", variation_set=3,
                                     notices=["Automatic used fal.ai (FLUX.1 Fill Pro), a paid service."])
            service.layers = [SimpleNamespace(id=1, origin=SimpleNamespace(width=24, height=24),
                                              rgba=bytes(24 * 24 * 4), label="Made by fal.ai · paid")]
            service.state.variations = ["Remove (fal.ai)"]
            bar = SimpleNamespace(service=service, profile=Path(tmp.name), fonts=ui.fonts(self.root),
                                  go=SimpleNamespace(disabled=False), tab=SimpleNamespace(get=lambda: "remove"),
                                  call_soon=lambda fn, *args: fn(*args))
            ws = SimpleNamespace(width=1440, height=900, mode="remove", panel=Mock(), sync=Mock(), notice=Mock())
            body = tk.Frame(self.root)
            body.pack()
            self.card = SimpleNamespace(body=body, ws=ws, bar=bar, close=Mock())

        def dispose(self):
            self.root.update_idletasks()
            for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                self.root.after_cancel(job)
            ui._cache.clear()
            ui.FONTS = None
            self.root.destroy()

        def test_the_results_card_title_names_the_provider_and_the_cost(self):
            review = canvas_results.results(self.card).__self__
            self.assertEqual(review.title.cget("text"), "Made by fal.ai · paid")
            # Round 2 (#15): the tooltip names the method; the notes are on the card's line, readable without hovering.
            self.assertEqual(ui.tip_of(review.title, SimpleNamespace(x=0, y=0)), "Made by fal.ai · paid")
            self.assertEqual(review.line.text["text"], "Automatic used fal.ai (FLUX.1 Fill Pro), a paid service.")
            # Short enough for one line of the card's title.
            self.assertLess(self.card.bar.fonts.bold.measure(review.title.cget("text")),
                            int(review.title.cget("wraplength")))
            review.cleanup()


if __name__ == "__main__":
    unittest.main()
