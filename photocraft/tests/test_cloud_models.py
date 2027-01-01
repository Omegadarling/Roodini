# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The one cloud model description (cloud_models), reference pictures, whole-picture edits and best-of menus.

Offline: fake clients and patched renderers only, no key of any provider, no network.
"""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests"), str(ROOT.parent / "gimp-roodini")]
try:
    import cloud_wire
    import key_ring  # noqa: F401  (no test asks for real keys)
    from roodini_photocraft import (
        canvas_submit,
        cloud_catalog,
        cloud_fal,
        cloud_http,
        cloud_images,
        cloud_jobs,
        cloud_menu,
        cloud_route,
        generate,
    )
    from roodini_photocraft import cloud_models as cm
    from roodini_photocraft.bridge import PCImage, PhotoCraftBridge
    from roodini_photocraft.cloud_settings import PROVIDERS, CloudSettings
    from roodini_photocraft.references import ReferenceImages
    from roodini_photocraft.service import AUTO_EDIT, JobState, Service

    from roodini.geometry import Rect
finally:
    del sys.path[:4]

KEY = "offline-placeholder"
GPT = "cloud:openai:gpt-image-2.6-sunburst"
FAL = "cloud:fal:fal-ai/flux-pro/v1/fill"
SIZE = (320, 256)


def png(size=(24, 16), colour="red", **info):
    image = Image.new("RGB", size, colour)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", **info)
    return buffer.getvalue()


def opened(blob):
    image = Image.open(io.BytesIO(blob))
    image.load()
    return image


class Fake:
    """A cloud client that answers every request with a picture of the size asked for."""

    def __init__(self, size):
        self.size = size
        self.json = Mock(return_value={"data": [{"b64_json": "x"}]})
        self.multipart = Mock(return_value={"data": [{"b64_json": "x"}]})
        self.image = Mock(side_effect=lambda *a, **k: Image.new("RGBA", self.size, "green"))
        self.pause = Mock()
        self.notes, self.cost = [], None


class Description(unittest.TestCase):
    def test_every_builtin_model_is_a_valid_description(self):
        models = cm.builtin()
        self.assertEqual(len({m.id for m in models}), len(models))
        self.assertEqual([m.provider for m in models], sorted((m.provider for m in models), key=cm.PROVIDERS.index))
        for model in models:
            with self.subTest(model=model.id):
                self.assertTrue(set(model.tasks) <= set(cm.TASKS))
                self.assertIn(model.mask, cm.MASKS)
                self.assertTrue(callable(cm.module(model.provider).request))
                self.assertEqual(cloud_catalog.validate(model.row()), model.row())
                self.assertEqual(json.loads(json.dumps(model.row())), model.row())
                if not model.sends_pictures:
                    self.assertEqual((model.tasks, dict(model.references)), (("generate",), {}))
        self.assertEqual(cm.find(GPT).max_references("instruct"), 15)
        self.assertEqual(cm.find(FAL).max_references("edit"), 0)

    def test_invalid_descriptions_are_refused(self):
        good = dict(provider="fal", model="fal-ai/x", name="X", tasks=("edit",))
        cm.CloudModel(**good)
        for change in ({"provider": "other"}, {"model": "../x"}, {"model": "a//b"}, {"model": "x y"},
                       {"name": "<b>X</b>"}, {"name": " X"}, {"name": ""}, {"tasks": ("select",)}, {"tasks": ()},
                       {"tasks": ("edit", "edit")}, {"references": {"generate": 1}}, {"references": {"edit": 17}},
                       {"references": {"edit": True}}, {"mask": "grey"}, {"seed": 1},
                       {"default_on": ("generate",)}, {"default_on": ("edit", "bogus")},
                       {"sends_pictures": False}, {"size": "free"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cm.CloudModel(**{**good, **change})
        with self.assertRaises(ValueError):
            cm.CloudModel("bananaapi", "x", "X", ("generate",), references={"generate": 1}, sends_pictures=False)
        self.assertEqual(cm.CloudModel(**good, default_on=True).default_on, ("edit",))
        self.assertEqual(cm.CloudModel(**{**good, "tasks": ("instruct",)}).tools(), ("edit",))
        self.assertEqual(cm.tool_of("instruct"), "edit")

    def test_size_rules(self):
        free = cm.FREE
        for size in ((1, 1), (1920, 1080), (997, 1248), (100, 300)):
            a, b = free.frame(size)
            self.assertEqual((a % 16, b % 16), (0, 0))
            self.assertLessEqual(a * b, 1600000)
        with self.assertRaises(ValueError):
            free.frame((900, 100))
        ratios = cm.SizeRule("ratios", ratios=("1:1", "16:9", "9:16"), tiers=(("1K", 2_000_000), ("2K", 1e18)))
        self.assertEqual((ratios.ratio((1920, 1080)), ratios.ratio((500, 480)), ratios.ratio((400, 900))),
                         ("16:9", "1:1", "9:16"))
        self.assertEqual((ratios.tier((1000, 1000)), ratios.tier((3000, 3000))), ("1K", "2K"))
        for bad in ({"kind": "other"}, {"kind": "ratios"}, {"kind": "ratios", "ratios": ("wide",)}, {"multiple": 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                cm.SizeRule(**bad)

    def test_validate_never_replays_catalog_metadata(self):
        row = cm.find(FAL).row()
        forged = dict(row, references={"edit": 9}, mask="black", sends_pictures=False, options={"url": "x"},
                      default_on=["edit"], size={"kind": "free", "high": 99999}, name="Other", tasks=["instruct"])
        self.assertEqual(cloud_catalog.validate(forged), row)
        found = {"id": "cloud:openrouter:studio/still", "provider": "openrouter", "name": "Still",
                 "tasks": ["generate"], "ratios": ["1:1"], "resolution": "1K", "output_format": "png",
                 "supports_n": False,
                 "references": {"generate": 8}, "mask": "black", "default_on": ["generate"], "url": "https://x"}
        clean = cloud_catalog.validate(found)
        self.assertEqual((clean["references"], clean["mask"], clean["default_on"]), ({}, "white", []))
        self.assertNotIn("url", clean)
        self.assertEqual(cloud_catalog.validate(clean), clean)
        for change in ({"tasks": ["generate", "instruct"]}, {"id": "cloud:openrouter:studio/../x"},
                       {"provider": "fal"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                cloud_catalog.validate(dict(found, **change))


class SameRequests(unittest.TestCase):
    """Every model 0.50 had, and Automatic's choice for each provider and task it had, sends what 0.50 sent. Models
    added since are new cases, left out of the comparison."""

    def test_requests_match_050(self):
        saved = json.loads((ROOT / "tests" / "cloud_requests_050.json").read_text("utf-8"))
        now = json.loads(json.dumps(cloud_wire.record()))  # as the saved record: tuples are lists
        self.assertEqual(sorted(set(saved) - set(now)), [])
        self.assertEqual(len(saved), 77)
        shown = json.loads((ROOT / "tests" / "cloud_pictures_050.json").read_text("utf-8"))
        if sys.platform != "win32":  # not packed by the zlib that packed 0.50's: what the pictures show is compared
            now = cloud_wire.unpacked(now, {name: cloud_wire.shows(data) for name, data in cloud_wire.SENT.items()})
            saved = cloud_wire.unpacked(saved, shown)
        for case, expected in saved.items():
            with self.subTest(case=case):
                self.assertEqual(now[case], expected)
        if sys.platform == "win32":  # the very same files, so the list the other systems go by is right
            self.assertEqual({name: cloud_wire.shows(cloud_wire.SENT[name]) for name in shown}, shown)


class References(unittest.TestCase):
    def setUp(self):
        self.client = Fake(cm.FREE.frame(SIZE))
        self.picture = Image.new("RGBA", SIZE, "#b4b49c")
        self.mask = Image.new("L", SIZE)
        self.mask.paste(255, (80, 48, 240, 208))
        self.refs = (png(colour="red", pnginfo=None), png((30, 30), "blue"))

    def test_generate_with_references_sends_them_as_inputs(self):
        result = cm.render(cm.find(GPT), KEY, "generate", "a cat like these", SIZE, None, None, self.client,
                           references=self.refs)
        self.assertEqual(result.size, SIZE)
        self.client.json.assert_not_called()
        args, kwargs = self.client.multipart.call_args
        self.assertEqual(args, ("https://api.openai.com/v1/images/edits",))
        files = kwargs["files"]
        self.assertEqual([(name, entry[0]) for name, entry in files],
                         [("image[]", "reference-1.png"), ("image[]", "reference-2.png")])
        self.assertEqual([opened(entry[1]).size for _, entry in files], [(24, 16), (30, 30)])
        self.assertEqual(kwargs["fields"]["model"], "gpt-image-2.6-sunburst")

    def test_edit_sends_the_picture_first_then_references_then_the_mask(self):
        cm.render(cm.find(GPT), KEY, "edit", "in this style", SIZE, self.picture, self.mask, self.client,
                  references=self.refs[:1])
        files = self.client.multipart.call_args.kwargs["files"]
        self.assertEqual([(name, entry[0]) for name, entry in files],
                         [("image[]", "canvas.png"), ("image[]", "reference-1.png"), ("mask", "mask.png")])
        reference = opened(files[1][1][1])
        self.assertEqual(reference.getpixel((0, 0)), (255, 0, 0))
        self.assertFalse(set(reference.info) - {"dpi"})

    def test_the_real_form_carries_every_picture_offline(self):
        client = cloud_http.Client("openai", lambda: None)
        client.opener = Mock()
        answer = cm.b64(Image.new("RGB", cm.FREE.frame(SIZE), "#52aa24"))
        client.opener.open.return_value = io.BytesIO(json.dumps({"data": [{"b64_json": answer}]}).encode())
        result = cm.render(cm.find(GPT), KEY, "edit", "in this style", SIZE, self.picture, self.mask, client,
                           references=self.refs)
        self.assertEqual(result.size, SIZE)
        request = client.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.openai.com/v1/images/edits")
        self.assertEqual(request.data.count(b'name="image[]"'), 3)
        for name in (b"canvas.png", b"reference-1.png", b"reference-2.png", b"mask.png"):
            self.assertIn(b'filename="' + name + b'"', request.data)
        self.assertLess(request.data.index(b"canvas.png"), request.data.index(b"reference-1.png"))
        self.assertNotIn(KEY.encode(), request.data)

    def test_limits_and_words_only_providers_refuse_before_sending(self):
        for model, task, picture, mask, refs in (
            (cm.find(GPT), "edit", self.picture, self.mask, self.refs * 8),
            (cm.find(GPT), "remove", self.picture, self.mask, self.refs[:1]),
            (cm.find(FAL), "edit", self.picture, self.mask, self.refs[:1]),
            (cm.find("cloud:bananaapi:generate-3"), "generate", None, None, self.refs[:1]),
        ):
            with self.subTest(model=model.id, task=task), self.assertRaises(ValueError):
                cm.render(model, KEY, task, "x", SIZE, picture, mask, self.client, references=refs)
        with self.assertRaisesRegex(ValueError, "takes 15 references"):
            cm.render(cm.find(GPT), KEY, "edit", "x", SIZE, self.picture, self.mask, self.client,
                      references=self.refs * 8)
        self.assertFalse(self.client.json.called or self.client.multipart.called or self.client.image.called)


class Polarity(unittest.TestCase):
    def test_black_polarity_models_get_the_inverted_selection(self):
        seen = {}

        def request(client, key, job):
            seen[job.model.mask] = (job.mask(), job.mask((SIZE[0] // 2, SIZE[1] // 2)), job.selection)
            return Image.new("RGB", SIZE)

        fake = SimpleNamespace(request=request)
        mask = Image.new("L", SIZE)
        mask.paste(96, (60, 40, 100, 80))  # a soft edge: part of the edit area for both polarities
        mask.paste(255, (100, 80, 200, 160))
        picture = Image.new("RGB", SIZE, "white")
        with patch.object(cm, "module", return_value=fake):
            for polarity in cm.MASKS:
                model = cm.CloudModel("fal", "test/" + polarity, "Test", ("edit",), mask=polarity)
                cm.render(model, KEY, "edit", "x", SIZE, picture, mask, Mock())
        white, half_white, selection = seen["white"]
        black, half_black, _ = seen["black"]
        self.assertEqual((white.getpixel((150, 120)), white.getpixel((5, 5)), white.getpixel((70, 50))), (255, 0, 255))
        self.assertEqual((black.getpixel((150, 120)), black.getpixel((5, 5)), black.getpixel((70, 50))), (0, 255, 0))
        self.assertEqual(half_black.size, (SIZE[0] // 2, SIZE[1] // 2))
        self.assertEqual(half_black.getpixel((75, 60)), 0)
        self.assertEqual(half_white.getpixel((75, 60)), 255)
        self.assertEqual(selection.getpixel((70, 50)), 255)  # the hook may also read Roodini's own


class Instruct(unittest.TestCase):
    def test_whole_picture_edit_sends_the_picture_and_no_mask(self):
        client = Fake(cm.FREE.frame(SIZE))
        picture = Image.new("RGBA", SIZE, "#b4b49c")
        result = cm.render(cm.find(GPT), KEY, "instruct", "Make it night", SIZE, picture, None, client)
        self.assertEqual(client.multipart.call_args.kwargs["fields"]["background"], "opaque")
        self.assertEqual(result.size, SIZE)
        files = client.multipart.call_args.kwargs["files"]
        self.assertEqual(list(files), ["image[]"])
        self.assertEqual(client.multipart.call_args.kwargs["fields"]["prompt"], "Make it night")
        for model, mask in ((cm.find(GPT), Image.new("L", SIZE, 255)), (cm.find(FAL), None)):
            with self.assertRaises(ValueError):
                cm.render(model, KEY, "instruct", "x", SIZE, picture, mask, client)
        self.assertEqual(client.multipart.call_count, 1)

    def test_automatic_routes_whole_picture_edits_only_to_instruct_models(self):
        self.assertEqual(cloud_images.MODELS["openai", "instruct"], "GPT Image 2.5 Sunburst")
        pool, choice = cloud_route.options(set(PROVIDERS), "instruct", "Make it night")
        # fal and Runware: FLUX 3.1 (0.51)
        self.assertEqual((set(pool), choice), ({"openai", "fal", "runware"}, "openai"))
        self.assertEqual(cloud_route.options({"magnific", "bananaapi"}, "instruct", "x"),
                         ({}, cloud_route.LOCAL))
        self.assertEqual(cloud_jobs.automatic_providers(("openai", "fal"), "instruct", "Make it night"), ("openai",))
        self.assertEqual(cloud_jobs.automatic_providers(("fal",), "instruct", "Make it night"), ("fal",))
        self.assertEqual(cloud_jobs.automatic_providers(("bananaapi",), "instruct", "Make it night"), ())

    def test_menus_offer_only_instruct_models_for_the_whole_picture(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {v[1]: "" for v in PROVIDERS.values()}):
            cloud = CloudSettings(folder)
            with patch("roodini_photocraft.cloud_settings._key", return_value=(KEY, "saved")):
                cloud.configure({"enabled": True, "allow_images": True,
                                 "providers": {"openai": {"enabled": True}, "fal": {"enabled": True}}})
                cloud.set_model(GPT, ["edit"])
                cloud.set_model(FAL, ["edit"])
                self.assertLessEqual({GPT, FAL}, {c[0] for c in cloud.choices("edit")})  # with fal's best-of
                whole = [c[0] for c in cloud.choices("instruct")]
                self.assertIn(GPT, whole)
                self.assertNotIn(FAL, whole)
                self.assertTrue(all("instruct" in cm.find(choice).tasks for choice in whole))
                self.assertEqual(cloud.manual(GPT, "instruct")["id"], GPT)
                with self.assertRaises(ValueError):
                    cloud.manual(FAL, "instruct")
                self.assertEqual(cloud.describe(GPT)["references"]["instruct"], 15)
                cloud.configure({"allow_images": False})
                self.assertEqual(cloud.describe(GPT)["references"], {})  # no pictures leave: no references either
                self.assertEqual(cloud.choices("instruct"), [])


class BestOf(unittest.TestCase):
    """default_on decides the menus until the artist chooses; a saved choice always wins."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        best = [cm.CloudModel("fal", "fal-ai/best", "Best", ("generate", "edit"), default_on=("generate",)),
                cm.CloudModel("fal", "fal-ai/new-off", "New, off", ("generate",))]
        original = cloud_fal.catalog
        stack.enter_context(patch.object(cloud_fal, "catalog", lambda: original() + best))
        self.best, self.off = "cloud:fal:fal-ai/best", "cloud:fal:fal-ai/new-off"

    def status(self, menu):
        return {row["id"]: row for row in menu.status()}

    def test_best_of_models_show_until_the_artist_chooses(self):
        menu = cloud_menu.CloudMenu(self.folder)
        rows = self.status(menu)
        self.assertEqual((rows[self.best]["modes"], rows[self.best]["added"]), (["generate"], True))
        self.assertEqual((rows[self.off]["modes"], rows[self.off]["available"]), ([], True))
        self.assertEqual(menu.require(self.best, "generate")["id"], self.best)
        with self.assertRaises(ValueError):
            menu.require(self.best, "edit")
        menu.set_model(self.best, [])  # the artist takes it out: it stays out
        self.assertFalse(self.status(cloud_menu.CloudMenu(self.folder))[self.best]["added"])
        menu.set_model(self.best, ["edit"])
        self.assertEqual(self.status(cloud_menu.CloudMenu(self.folder))[self.best]["modes"], ["edit"])
        saved = json.loads((self.folder / "cloud-models.json").read_text("utf-8"))
        self.assertEqual((saved["version"], saved["added"], saved["off"]), (1, {self.best: ["edit"]}, []))

    def test_an_update_never_resets_saved_choices(self):
        # A 0.50 file: the artist's own choices and no "off" list. Its choices stay; the update's best-of model joins.
        (self.folder / "cloud-models.json").write_text(json.dumps({
            "version": 1, "catalog": [], "added": {GPT: ["generate"]}, "missing": []}), "utf-8")
        rows = self.status(cloud_menu.CloudMenu(self.folder))
        self.assertEqual(rows[GPT]["modes"], ["generate"])
        self.assertEqual(rows[self.best]["modes"], ["generate"])
        self.assertEqual(rows[self.off]["modes"], [])
        (self.folder / "cloud-models.json").write_text(json.dumps({
            "version": 1, "catalog": [], "added": {}, "missing": [], "off": [self.best, "cloud:fal:gone"]}), "utf-8")
        menu = cloud_menu.CloudMenu(self.folder)
        self.assertEqual(menu.off, {self.best})
        self.assertFalse(self.status(menu)[self.best]["added"])


class _ServiceCase(unittest.TestCase):
    """A real Service and CloudSettings with an isolated profile, a mock editor and a patched renderer."""

    def build(self, *, images=True, automatic=False):
        stack = ExitStack()
        self.addCleanup(stack.close)
        profile = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.dict(os.environ, {env: "test-only" for _, env in PROVIDERS.values()}))
        svc = self.svc = Service.__new__(Service)
        svc._thread = None
        svc._warm = Mock()
        svc._operation_lock = threading.Lock()
        svc.cloud = CloudSettings(profile)
        svc.configure_cloud({"enabled": True, "allow_images": images, "allow_automatic": automatic,
                             "providers": {"openai": {"enabled": True}, "fal": {"enabled": True}}})
        svc.state = JobState()
        svc.layers = []
        svc.references, svc.generate_references = ReferenceImages(), ReferenceImages()
        svc.app = Mock()
        svc.app.paths.temp = profile
        svc.app.settings = SimpleNamespace(remote_fibo=True, fibo_source="studio", hidden_models=[])
        self.bridge = svc.bridge = Mock()
        self.image = PCImage(self.bridge, "test", 0)
        self.source = Image.new("RGBA", SIZE, "#b4b49c")
        ImageDraw.Draw(self.source).ellipse((84, 52, 236, 204), fill="#c41825")
        self.selection = None  # Edit with no selection
        self.bridge.active_image.return_value = self.image
        self.bridge.history.return_value = ["Open"]
        self.bridge._revision.return_value = 42
        self.bridge._read_snapshot.side_effect = lambda image: (self.source, self.selection)
        self.bridge._snapshot.side_effect = lambda image: PhotoCraftBridge._snapshot(self.bridge, image)
        self.bridge.finish.side_effect = self.finish
        self.render = stack.enter_context(patch.object(cloud_catalog, "render", side_effect=self.picture))
        self.automatic = stack.enter_context(patch.object(cloud_images, "render", side_effect=self.picture))
        svc._edit_auto = Mock()
        svc._remove_auto = Mock()

    @staticmethod
    def picture(*args, **kwargs):
        result = Image.new("RGB", args[4], "#4182c8")
        ImageDraw.Draw(result).line((0, 0, *result.size), fill="#dccf86", width=13)
        return result

    def finish(self, image):
        self.bridge.history.return_value = ["Open", "OpenFill"]
        self.bridge._revision.return_value = 43

    def run_job(self, kind, params, expected="done"):  # noqa: D401 - the service's own thread, joined
        self.svc.start(kind, params)
        self.svc._thread.join(10)
        self.assertEqual(self.svc.state.state, expected, self.svc.state.message)


class ManualReferences(_ServiceCase):
    def test_nothing_is_sent_without_the_picture_switch(self):
        self.build(images=False)
        self.svc.cloud.set_model(GPT, ["generate"])
        self.svc.generate_references.add("ref.png", png())
        self.bridge.active_image.return_value = None
        request = {"model": GPT, "prompt": "a cat like this", "useReferences": True, "width": 448, "height": 320}
        with self.assertRaisesRegex(ValueError, "Allow sending"):
            self.svc.start(generate.KIND, request)
        self.assertIsNone(self.svc._thread)
        self.render.assert_not_called()
        # Without references Generate still sends only the words, with the switch off.
        self.run_job(generate.KIND, {"model": GPT, "prompt": "a cat", "width": 448, "height": 320})
        self.assertNotIn("references", self.render.call_args.kwargs)
        self.assertEqual(self.render.call_args.args[5:7], (None, None))

    def test_references_go_to_a_model_that_takes_them(self):
        self.build()
        self.svc.cloud.set_model(GPT, ["generate"])
        self.svc.generate_references.add("one.png", png(colour="red"))
        self.svc.generate_references.add("two.png", png(colour="blue"))
        self.bridge.active_image.return_value = None
        self.run_job(generate.KIND, {"model": GPT, "prompt": "a cat like these", "useReferences": True,
                                     "width": 448, "height": 320})
        sent = self.render.call_args.kwargs["references"]
        self.assertEqual([opened(blob).getpixel((0, 0)) for blob in sent], [(255, 0, 0), (0, 0, 255)])
        self.assertEqual(self.render.call_args.args[2], "generate")

    def test_a_model_without_references_is_refused_before_any_job(self):
        self.build()
        self.svc.cloud.set_model(FAL, ["edit"])
        self.svc.references.add("ref.png", png())
        self.selection = Image.new("L", SIZE)
        self.selection.paste(255, (80, 48, 240, 208))
        with self.assertRaisesRegex(ValueError, "takes no reference pictures"):
            self.svc.start("fill", {"model": FAL, "prompt": "in this style", "useReferences": True})
        self.svc.references.clear()
        self.svc.cloud.set_model(GPT, ["edit"])
        with self.assertRaisesRegex(ValueError, "references changed"):
            self.svc.start("fill", {"model": GPT, "prompt": "x", "useReferences": True})
        self.assertIsNone(self.svc._thread)
        self.render.assert_not_called()


class WholePicture(_ServiceCase):
    def test_a_picked_instruct_model_edits_the_whole_picture_without_a_mask(self):
        self.build()
        self.svc.cloud.set_model(GPT, ["edit"])
        self.run_job("fill", {"model": GPT, "prompt": "Make it night", "wholePicture": True})
        row, _key, task, words, size, picture, mask, _client = self.render.call_args.args
        self.assertEqual((row["id"], task, words, size, mask), (GPT, "instruct", "Make it night", SIZE, None))
        self.assertIs(picture, self.source)
        (layer,) = self.svc.layers
        self.assertEqual(layer.origin, Rect(0, 0, *SIZE))
        self.assertEqual(layer.mask, b"\xff" * (SIZE[0] * SIZE[1]))
        self.assertEqual(layer.name, "Edit (OpenAI) · GPT Image 2.6 Sunburst")

    def test_whole_picture_needs_a_model_that_makes_one(self):
        self.build()
        self.svc.cloud.set_model(FAL, ["edit"])
        for model, extra in ((FAL, {}), (GPT, {"remove": True, "removal": GPT, "model": "active"}),
                             ("local-model", {}), (GPT, {"wholePicture": "yes"})):
            params = {"model": model, "prompt": "Make it night", "wholePicture": True, **extra}
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.svc.start("fill", params)
        self.assertIsNone(self.svc._thread)
        self.render.assert_not_called()

    def test_automatic_sends_whole_picture_edits_only_to_instruct_providers(self):
        self.build(automatic=True)
        self.svc._job("fill", {"model": AUTO_EDIT, "prompt": "Make it night", "wholePicture": True})
        self.assertEqual(self.svc.state.state, "done", self.svc.state.message)
        provider, _key, task, _words, size, _picture, mask, _client = self.automatic.call_args.args
        self.assertEqual((provider, task, size, mask), ("openai", "instruct", SIZE, None))
        self.assertEqual([layer.label for layer in self.svc.layers], ["Made by OpenAI · paid"])
        self.svc._edit_auto.assert_not_called()

    def test_automatic_without_an_instruct_provider_says_so_and_stays_off_the_computer(self):
        self.build(automatic=True)
        self.svc.configure_cloud({"providers": {"openai": {"enabled": False}, "fal": {"enabled": False}}})
        self.svc._job("fill", {"model": AUTO_EDIT, "prompt": "Make it night", "wholePicture": True})
        self.assertEqual(self.svc.state.state, "error")
        self.assertIn("whole picture", self.svc.state.message)
        self.automatic.assert_not_called()
        self.svc._edit_auto.assert_not_called()
        self.svc.app.generative_fill.assert_not_called()

    def fail_whole(self, error, *, advisor=None):
        """A whole-picture Automatic edit whose renderer (or advisor) raises ``error``: the service's words."""
        self.build(automatic=True)
        patched = patch.object(cloud_jobs.cloud_advice, "advise", side_effect=advisor or (lambda *a: "openai"))
        advise = patched.start()
        self.addCleanup(patched.stop)
        if advisor:
            self.svc.configure_cloud({"providers": {"anthropic": {"enabled": True}}})
        self.automatic.side_effect = error
        self.svc._job("fill", {"model": AUTO_EDIT, "prompt": "Make it night", "wholePicture": True})
        state = self.svc.state
        self.assertEqual(state.state, "error")
        said = " ".join([state.message, state.detail, *state.notices])
        self.assertNotIn("on your computer", said)
        self.assertNotIn("no paid service", said)
        self.assertNotIn("secret-should-not-appear", said + str(self.svc.app.log.mock_calls))
        self.svc._edit_auto.assert_not_called()
        self.svc.app.generative_fill.assert_not_called()
        return state, advise

    def test_a_failed_whole_picture_edit_says_why_and_promises_no_local_run(self):
        # 0.51.1 said "Automatic runs on your computer instead" and then that there was no paid service.
        state, _advise = self.fail_whole(cloud_http.CloudError("Provider returned HTTP 402."))
        self.assertEqual(state.message, "Your OpenAI account needs credit. No other model was run.")
        self.assertEqual(state.actions, ["cloud"])
        self.automatic.assert_called_once()

    def test_a_failed_whole_picture_edit_never_shows_an_unexpected_error_text(self):
        state, _advise = self.fail_whole(RuntimeError("secret-should-not-appear"))
        self.assertIn("OpenAI could not return a usable picture", state.message)
        self.automatic.assert_called_once()

    def test_a_failed_advisor_ends_a_whole_picture_edit_before_any_picture_is_sent(self):
        state, advise = self.fail_whole(None, advisor=RuntimeError("secret-should-not-appear"))
        self.assertIn("Anthropic could not choose a service for this edit, so no picture was sent", state.message)
        self.assertEqual(state.actions, ["cloud"])
        advise.assert_called_once()
        self.automatic.assert_not_called()

    def test_the_edit_card_sends_whole_picture_with_no_selection(self):
        self.build()
        self.svc.cloud.set_model(GPT, ["edit"])
        ws = Mock(active=True, pending=False, mode="fill", document_key="doc", selection_key="none")
        bar = ws.bar
        bar.service = Mock(cloud=self.svc.cloud, layers=[], busy=Mock(return_value=False))
        bar.go.disabled = False
        bar.tab.get.return_value = ws._tab.return_value = "fill"
        bar.canvas_bars = SimpleNamespace(mode="fill", edit_whole_for=None)
        bar.watcher.snapshot.return_value = {"connected": True, "document": {"width": 320, "height": 256},
                                             "documentKey": "doc", "selectionKey": "none"}
        bar._model.return_value = GPT
        bar._reference_options.return_value = (15, "")
        bar.service.reference_rows.return_value = []
        bar.variation_count.return_value = 1
        bar.refresher.get.return_value = {}
        ws.drafts, ws.settings = {"fill": Mock()}, {"fill": {}}
        ws.drafts["fill"].get.return_value = "Make it night"
        canvas_submit.submit(ws)
        kind, params = bar.service.start.call_args.args
        self.assertEqual((kind, params["model"], params["wholePicture"]), ("fill", GPT, True))
        bar._model.return_value = FAL  # a model that edits only a selection: no run without one
        bar.service.start.reset_mock()
        canvas_submit.submit(ws)
        bar.service.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
