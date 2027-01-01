# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 2 #15: say what happened, in plain words, and leave it there.

outcome words a failed job in the companion's own words (never GIMP's menus), with buttons and the technical text
kept apart; the progress line names what the engine does in plain words; a finished job's line stays on its tool's
card (canvas_say) until it is closed or a run starts; the shadow look-up says when nothing was found or looked for.
"""

import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]

from PIL import Image, ImageDraw  # noqa: E402
from roodini_photocraft import canvas_layout, canvas_say, cast, comfy_connection, engine_link, outcome  # noqa: E402
from roodini_photocraft.bridge import BridgeError  # noqa: E402
from roodini_photocraft.control import ControlError  # noqa: E402
from roodini_photocraft.service import JobState, Service, _check_scope, _missed, _tool_of  # noqa: E402
from roodini_photocraft.wevisone import NothingFound, SelectModelMissing  # noqa: E402

from roodini.backend import (  # noqa: E402
    BackendError,
    BackendUnavailable,
    GenerationTimeout,
    ModelMissing,
    OutOfMemory,
    UnsupportedGpu,
    WorkflowRejected,
)
from roodini.backends.comfy import CONNECTION_LOST  # noqa: E402
from roodini.server import port_in_use_message  # noqa: E402

URL = "http://127.0.0.1:8000"
BANNED = ("Filters >", "Engine >", "GIMP", "openfill.log", "roodini.log", "RuntimeError", "Error:", "backend", " node")


def remote_app(label="Studio"):
    app = Mock()
    app.settings = SimpleNamespace(remote_fibo=True, url=URL, fibo_source="studio", hidden_models=[], model_modes={},
                                   comfy_servers=())
    app.source = SimpleNamespace(ssh_alias=None, label=label)
    app.source_label.return_value = label
    return app


def local_app():
    app = Mock()
    app.settings = SimpleNamespace(remote_fibo=False, hidden_models=[], model_modes={})
    return app


def raised(error):
    try:
        raise error
    except BaseException as err:  # noqa: BLE001
        return err


class Clean(unittest.TestCase):
    def setUp(self):
        for module in (engine_link, comfy_connection):
            if hasattr(module, "_reset"):
                module._reset()
                self.addCleanup(module._reset)

    def plain(self, told, words=32):
        for banned in BANNED:
            self.assertNotIn(banned, told.text)
        self.assertLessEqual(len(told.text.split()), words, told.text)
        for banned in ("Filters > Roodini", "Filters > OpenFill", "Engine > Check", "GIMP profile", "roodini.log",
                       "openfill.log"):
            self.assertNotIn(banned, told.detail)


class ExplainTests(Clean):
    """Failures built from the shared core's own texts and classes."""

    def test_a_computer_that_stopped_during_the_job(self):
        remote = outcome.explain(raised(BackendUnavailable(CONNECTION_LOST)), tool="fill", app=remote_app())
        self.assertEqual(remote.text, "Studio stopped answering. Nothing was changed.")  # the computer group's words
        self.assertEqual(remote.actions, ("computer", "again"))
        local = outcome.explain(raised(BackendUnavailable(CONNECTION_LOST)), tool="fill", app=local_app())
        self.assertIn("The AI engine on this computer stopped during the job", local.text)
        self.assertEqual(local.actions, ("log", "again"))
        self.plain(remote)
        self.plain(local)

    def test_a_remote_computer_that_is_not_answering_uses_engine_link_words(self):
        err = raised(BackendUnavailable(f"Studio is not answering at {URL}. Start ComfyUI on Studio, then use "
                                        "Engine > Check."))
        told = outcome.explain(err, tool="fill", app=remote_app())
        link = engine_link.for_app(remote_app())
        self.assertEqual(told.text, link.sentence(engine_link.NOT_ANSWERING))
        self.assertEqual(told.actions, ("computer", "again"))
        self.assertIn(URL, told.detail)
        self.plain(told)
        select = outcome.explain(err, tool="select", app=remote_app())
        self.assertTrue(select.text.endswith("Nothing was selected."))

    def test_this_computers_engine_problems(self):
        app = local_app()
        cases = (
            (BackendUnavailable(port_in_use_message("127.0.0.1", 8188)), "port", ("setup",)),
            (BackendUnavailable(f"ComfyUI is not running at {URL}. Start ComfyUI yourself, or turn on 'Start backend "
                                "automatically' in Filters > Roodini > Generative Fill Settings, then press Check "
                                "backend."), "not running", ("setup", "again")),
            (BackendUnavailable(f"ComfyUI did not start at {URL} (gave up after 90 s). Check the ComfyUI folder."
                                "\nlog line\n" * 40), "did not start", ("log", "again")),
            (ModelMissing("ComfyUI was not found at 'C:/nowhere'"), "needs an AI engine", ("setup",)),
        )
        for error, words, actions in cases:
            with self.subTest(words=words):
                told = outcome.explain(raised(error), app=app)
                self.assertIn(words, told.text)
                self.assertEqual(told.actions, actions)
                self.plain(told)
                self.assertLess(len(told.text), 200)

    def test_the_engine_roodini_has_put_here_is_off(self):
        """No word of ComfyUI, and the button that helps comes first."""
        app = local_app()
        app.server = SimpleNamespace(own_engine=lambda: {"python": "p"})
        told = outcome.explain(raised(BackendUnavailable(f"ComfyUI is not running at {URL}. Start ComfyUI yourself.")), app=app)
        self.assertEqual((told.text, told.actions), (engine_link.OWN_OFF, ("start", "again")))
        self.assertIn(told.actions[0], outcome.ACTIONS)

    def test_the_engines_own_failures(self):
        app = remote_app()
        cases = (
            (OutOfMemory("CUDA out of memory"), "fill", "ran out of memory. Try a smaller selection"),
            (OutOfMemory("CUDA out of memory"), "generate", "Make fewer pictures at once"),
            (GenerationTimeout("no result after 240 s"), "fill", "gave no result after 4 minutes"),
            (ModelMissing("flux.safetensors"), "fill", "is missing a file this model needs"),
            (UnsupportedGpu("no kernel image"), "fill", "cannot use its graphics card"),
            (WorkflowRejected("the workflow finished without producing an image"), "fill", "finished without a result"),
            (WorkflowRejected("node 12 failed: bad input"), "fill", "could not run this model"),
        )
        for error, tool, words in cases:
            with self.subTest(words=words):
                told = outcome.explain(raised(error), tool=tool, app=app)
                self.assertIn(words, told.text)
                self.assertTrue(told.text.startswith(("Studio", "The graphics card on Studio", "ComfyUI on Studio")))
                self.plain(told)
                self.assertIn(type(error).__name__, told.detail)

    def test_photocraft_and_the_picture(self):
        closed = outcome.explain(raised(BridgeError("the picture 'Lake.pcraft' that Roodini opened is no longer open "
                                                    "in PhotoCraft")))
        self.assertEqual(closed.text, "“Lake.pcraft” was closed while this ran, so nothing was added.")
        quiet = outcome.explain(raised(ControlError("timed out")))
        self.assertEqual(quiet.actions, ("again",))
        self.assertIn("PhotoCraft did not answer", quiet.text)
        big = outcome.explain(raised(BackendUnavailable("upload failed: HTTP 413 too large")), app=remote_app())
        self.assertIn("too large to send to Studio", big.text)

    def test_own_sentences_are_shown_as_written_and_anything_else_is_plain(self):
        try:
            _check_scope({"scope": "nowhere"})  # a refusal raised inside roodini_photocraft
        except ValueError as err:
            own = err
        told = outcome.explain(own)
        self.assertEqual(told.text, str(own))
        odd = outcome.explain(raised(ValueError("invalid literal for int() with base 10: 'x'")))
        self.assertEqual(odd.text, outcome.SOMETHING)
        self.assertIn("ValueError: invalid literal", odd.detail)
        self.assertEqual(odd.actions, ("log", "again"))
        key = outcome.explain(raised(KeyError("layers")))
        self.assertEqual(key.text, outcome.SOMETHING)
        late = outcome.explain(raised(RuntimeError("odd")), committing=True)
        self.assertIn("Check the Layers panel", late.text)
        core = outcome.explain(raised(BackendError("No supported editing models are available.")))
        self.assertEqual(core.text, "No supported editing models are available.")

    def test_select_failures(self):
        missing = outcome.explain(raised(SelectModelMissing("This ComfyUI cannot return the selection model's answers "
                                                            "in words.")), tool="select", app=remote_app())
        self.assertIn("Studio cannot run Select", missing.text)
        self.assertEqual(missing.actions, ("computer",))
        miss = outcome.explain(raised(NothingFound("No object found at that point. Click inside it or describe what to "
                                                   "select.")), tool="select")
        self.assertEqual(miss.actions, ("box",))
        boxed = outcome.explain(raised(NothingFound("No object found in that box. Draw a box around the whole "
                                                    "object or describe it.")), tool="select")
        self.assertEqual(boxed.actions, ())
        self.assertTrue(issubclass(SelectModelMissing, ValueError))  # every older handler still catches it

    def test_refusals_keep_their_own_words(self):
        first = "Finish the current job first."
        self.assertEqual(outcome.refusal(RuntimeError(first)), first)
        text = outcome.refusal(BackendUnavailable(f"Studio is not answering at {URL}. Start ComfyUI on Studio, then "
                                                  "use Engine > Check."), app=remote_app())
        self.assertNotIn("Engine >", text)

    def test_reasons_inside_notes(self):
        app = remote_app()
        self.assertEqual(outcome.reason(OutOfMemory("x"), app), "the graphics card ran out of memory")
        self.assertEqual(outcome.reason(BackendUnavailable(CONNECTION_LOST), app), "Studio stopped during the job")
        self.assertEqual(outcome.reason(GenerationTimeout("after 99 s"), app), "it took too long")
        self.assertEqual(outcome.reason(RuntimeError("RuntimeError: odd"), app), "something went wrong")
        self.assertEqual(outcome.reason(BackendUnavailable(f"Studio is not answering at {URL}."), app),
                         "Studio is not answering")


class CloudTests(unittest.TestCase):
    def test_each_reason_has_its_sentence_and_no_other_model_ran(self):
        for why, words, actions in (("Provider returned HTTP 401.", "did not accept your key", ("cloud",)),
                                    ("Provider returned HTTP 402.", "needs credit", ("cloud",)),
                                    ("Provider returned HTTP 403.", "refused this request. The key", ("cloud",)),
                                    ("Provider returned HTTP 429.", "is limiting requests", ()),
                                    ("Provider returned HTTP 400.", "because of the words or the picture", ()),
                                    ("Provider returned HTTP 503.", "had a problem of its own", ()),
                                    ("Cloud connection failed.", "Could not reach fal.ai", ()),
                                    ("Cloud request timed out.", "gave no result in time", ()),
                                    ("ValueError", "could not return a usable picture with Flux", ())):
            with self.subTest(why=why):
                said = outcome.cloud("fal.ai", "Flux", why)
                self.assertIsInstance(said, outcome.Said)
                self.assertIn(words, str(said))
                self.assertTrue(str(said).endswith("No other model was run."))
                self.assertEqual(said.actions, actions)
                told = outcome.explain(said)
                self.assertEqual((told.text, told.actions), (str(said), actions))

    def test_a_reply_never_reaches_the_words(self):
        from roodini_photocraft import cloud_jobs

        # Only a CloudError's text is kept; anything else by its type name alone.
        svc = SimpleNamespace(state=JobState(), cloud=Mock(), _check_document=lambda: None, _notice=Mock())
        svc.cloud.revision = 1
        svc.cloud.manual.return_value = {"id": "m", "provider": "fal", "tasks": ["edit"], "name": "Flux"}
        session = cloud_jobs._ManualSession(svc, 1, {"fal": "sk-secret"}, "m")
        with patch.object(cloud_jobs.cloud_http, "Client", Mock()), \
                patch("roodini_photocraft.cloud_catalog.render",
                      side_effect=RuntimeError("reply https://example.invalid/x?sig=1 sk-secret")), \
                self.assertRaises(outcome.Said) as caught:
            session.attempt("edit", "blue", (64, 64))
        text = str(caught.exception) + caught.exception.detail
        self.assertNotIn("sk-", text)
        self.assertNotIn("https://", text)
        self.assertIn("RuntimeError", caught.exception.detail)


class ProgressTests(unittest.TestCase):
    def line(self, raw, **kw):
        return outcome.progress_line(raw, **kw)[1]

    def test_engine_texts_become_plain_lines(self):
        self.assertEqual(self.line("Running node 12..."), "Getting ready…")
        self.assertEqual(self.line("Running node 12...", drawn=True), "Finishing…")
        self.assertEqual(self.line("Generating... step 3/8", index=1, count=3, word="Edit"), "Drawing result 2 of 3…")
        self.assertEqual(self.line("Generating... step 3/8", index=1, count=3, word="Repair"), "Drawing result 2 of 3…")
        self.assertEqual(self.line("Generating... step 3/8", index=1, count=5, word="Part"), "Drawing part 2 of 5…")
        self.assertEqual(self.line("Generating... step 3/8", batch=3), "Drawing 3 pictures…")
        self.assertEqual(self.line("Generating... step 1/8", generate=True), "Drawing the picture…")
        self.assertEqual(self.line("Repair 1/2: Removing object..."), "Result 1 of 2: removing object…")
        self.assertEqual(self.line("Finding the object with WeVisOne-VL…"), "Finding the object…")
        self.assertEqual(self.line("Uploading selection...", computer="Studio", local=False),
                         "Sending the picture to Studio…")
        self.assertEqual(self.line("Uploading selection..."), "Preparing…")
        self.assertEqual(self.line("Waiting for earlier jobs on the selected backend...", computer="Studio"),
                         "Waiting for other work on Studio to finish…")
        self.assertEqual(self.line("Downloading result..."), "Finishing…")  # nothing goes over a network here
        self.assertEqual(self.line("Downloading result...", computer="Studio", local=False), "Receiving the result…")
        self.assertEqual(self.line("Starting the AI backend... 12 s"), "Starting the AI engine on this computer… 12 s")
        for raw in ("Running node 3...", "Submitting workflow...", "Waiting for the AI backend...",
                    "Finding the object with WeVisOne-VL…"):
            text = self.line(raw, index=0, count=2, word="Edit")
            for banned in ("node", "backend", "workflow", "WeVisOne"):
                self.assertNotIn(banned, text)

    def test_the_runner_keeps_its_fraction_and_says_drawing_then_finishing(self):
        from roodini_photocraft.service import WebRunner

        state = JobState(state="running", stage=(1, 2), stage_word="Edit")
        app = SimpleNamespace(job_state=state, settings=SimpleNamespace(remote_fibo=False))
        runner = WebRunner(app, "Generative Fill", "Qwen")
        runner._progress(0.5, "Generating... step 2/4")
        self.assertEqual((state.text, state.fraction), ("Drawing result 2 of 2…", 0.75))
        runner._progress(0.9, "Running node 7...")
        self.assertEqual(state.text, "Result 2 of 2: finishing…")


class JobStateTests(unittest.TestCase):
    def test_notes_keep_their_level_and_notices_stay_strings(self):
        svc = Service.__new__(Service)
        svc.state = JobState()
        svc._notice("Automatic used Qwen.")
        svc._notice(cast.NOT_FOUND, "warn")
        svc._noted(cast.notice("shadow"), "done")
        st = svc.state.snapshot()
        self.assertEqual(st["notices"], ["Automatic used Qwen.", cast.NOT_FOUND, cast.notice("shadow")])
        self.assertEqual([n["level"] for n in st["notes"]], ["info", "warn", "done"])
        for key in ("serial", "tool", "detail", "actions", "document"):
            self.assertIn(key, st)

    def test_a_stand_in_notice_still_gets_its_text(self):
        svc = Service.__new__(Service)
        svc.state = JobState()
        svc._notice = svc.state.notices.append
        svc._noted("x", "warn")
        self.assertEqual(svc.state.notices, ["x"])

    def test_the_tool_of_each_job(self):
        request = SimpleNamespace(margins=(8, 0, 0, 0))
        for kind, params, tool in (("fill", {"remove": True}, "remove"), ("select", {"action": "grow"}, "remove"),
                                   ("select", {"action": "click"}, "select"), ("expand", {}, "expand"),
                                   ("fill", {"_canvas_request": request}, "expand"), ("fill", {}, "fill"),
                                   ("generate", {}, "generate"), ("fill", {"tool": "generate"}, "generate")):
            with self.subTest(kind=kind, params=params):
                self.assertEqual(_tool_of(kind, dict(params)), tool)


def service_with(app):
    svc = Service.__new__(Service)
    svc.app = svc._job_app = app
    svc.app_for = lambda mode: app
    svc.state = JobState()
    svc._operation_lock = threading.Lock()
    svc._thread = None
    svc._switching = False
    svc._warm = None
    svc.layers, svc.image = [], None
    svc.engine = ""
    from roodini_photocraft.references import ReferenceImages

    svc.references, svc.generate_references = ReferenceImages(), ReferenceImages()
    return svc


class FailedJobTests(Clean):
    def test_a_failed_job_keeps_plain_words_detail_and_buttons(self):
        app = remote_app()
        svc = service_with(app)
        svc.bridge = Mock()
        svc.bridge.active_image.side_effect = BackendUnavailable(
            f"Studio is not answering at {URL}. Start ComfyUI on Studio, then use Engine > Check.")
        engine_link.for_app(app).seen(True, "", time.monotonic())
        svc.state.state, svc.state.tool, svc.state.serial = "running", "fill", 4
        svc._job("fill", {"prompt": "blue"})
        st = svc.state.snapshot()
        self.assertEqual(st["state"], "error")
        self.assertNotIn("Engine >", st["message"])
        self.assertIn(URL, st["detail"])
        self.assertEqual(st["actions"], ["computer", "again"])
        self.assertEqual((st["tool"], st["serial"]), ("fill", 4))


class CastTests(Clean):
    def test_the_label_and_the_words_name_what_is_on_screen(self):
        self.assertEqual(cast.OPTION, "Include shadows and reflections")
        self.assertEqual(cast.notice("shadow"), "Its shadow was removed too.")
        self.assertIn("paint over the shadow and press Remove", cast.NOT_FOUND)  # what to do, and that the result is kept first
        for text in (cast.CLOUD_NO_SHADOW, cast.missed("off", "Studio"), cast.missed("busy", "Studio"),
                     cast.missed("model", "this computer")):
            self.assertIn("paint over the shadow", text)
        self.assertEqual(cast.missed("model", "this computer"),
                         "No shadow was looked for: the part that finds shadows is not on this computer. If you see one, keep the result "
                         "first, then paint over the shadow and press Remove it.")
        self.assertTrue(cast.missed("off", "Studio").startswith("Studio is not answering"))

    def test_a_computer_without_select_is_its_own_case(self):
        self.assertEqual(_missed(SelectModelMissing("This ComfyUI needs the WeVisOne-VL Detect node.")), "model")
        self.assertEqual(_missed(ValueError("This ComfyUI cannot return the selection model's answers in words.")), "")

    def removal(self, *, casts=None, fail=None, chosen=None, how="rorem", cast_on=True):
        from roodini_photocraft.bridge import PCImage
        from test_cast import OBJECT, matte, model, picture

        svc = Service.__new__(Service)
        svc.state = JobState(state="running")
        visible = picture().convert("RGBA")
        selection = matte(OBJECT) if chosen is None else chosen
        svc.bridge = SimpleNamespace(_snapshot=lambda image: (visible, image.widened if image.widened is not None
                                                              else selection))
        svc.app = Mock()
        svc.app.settings.hidden_models = []
        svc.app.installed_models.return_value = []
        svc._job_app = svc.app
        svc.app_for = Mock(return_value=svc.app)
        ask, segment, _asked, _described = model(casts=casts if casts is not None else {})

        def questions(app, cancel, seconds, **options):
            if fail:
                raise fail
            return ask, segment

        svc.selection = SimpleNamespace(model=SimpleNamespace(questions=questions))
        svc._remove_with = Mock(return_value=["layer"])
        svc._remove_auto = Mock(return_value=["one"])
        with patch.object(Service, "_take_rim_along", lambda self, image, automatic=False: None):
            svc._remove(PCImage(svc.bridge, "doc", 0), {"removal": how, "cast": cast_on}, 7, 1)
        return svc.state.snapshot()

    def test_nothing_found_is_a_quiet_line(self):
        """Mostly there is none. In 0.56 it was amber, after eight removals of five people that had left no shadow."""
        st = self.removal()
        self.assertEqual(st["notices"], [cast.NOT_FOUND])
        self.assertEqual(st["notes"][0]["level"], "info")

    def test_a_marked_shadow_and_a_thing_without_a_name_say_nothing(self):
        """Somebody paints over the shadow a removal has left: that none was found was said there, too."""
        from roodini_photocraft.cast import Cast

        for looked, name in (("none", "shadow"), ("none", "the shadow of a man"), ("none", "Reflection"), ("unnamed", "")):
            with self.subTest(name=name), patch("roodini_photocraft.cast.find", return_value=Cast(None, "", name, looked)):
                self.assertEqual(self.removal()["notices"], [])
        with patch("roodini_photocraft.cast.find", return_value=Cast(None, "", "man", "none")):
            self.assertEqual(self.removal()["notices"], [cast.NOT_FOUND])

    def test_unticked_or_already_selected_says_nothing(self):
        from test_cast import OBJECT, SHADOW, matte

        self.assertEqual(self.removal(cast_on=False)["notices"], [])
        # The shadow is already in the selection: the find lies inside it, so there is nothing to say.
        st = self.removal(casts={"shadow": [matte(SHADOW)]}, chosen=matte(OBJECT, SHADOW))
        self.assertNotIn(cast.NOT_FOUND, st["notices"])

    def test_a_computer_that_cannot_run_select_says_so_quietly_every_time(self):
        for _ in range(2):
            st = self.removal(fail=SelectModelMissing("This ComfyUI needs the WeVisOne-VL Detect node."))
            self.assertEqual(st["notices"], [cast.missed("model", "this computer")])
            self.assertEqual(st["notes"][0]["level"], "info")

    def test_a_shadow_taken_along_is_done(self):
        from test_cast import SHADOW, matte

        st = self.removal(casts={"shadow": [matte(SHADOW)]})
        self.assertEqual(st["notices"], [cast.notice("shadow")])
        self.assertEqual(st["notes"][0]["level"], "done")

    def test_a_hand_picked_cloud_model_says_it_does_not_look(self):
        svc = Service.__new__(Service)
        svc.state = JobState(state="running")
        svc.app = svc._job_app = Mock()
        svc._take_rim_along = Mock()
        svc._check_document = lambda: None
        from roodini_photocraft import cloud_jobs

        with patch.object(cloud_jobs, "fill", return_value=["layer"]):
            svc._remove(SimpleNamespace(widened=None), {"removal": "cloud:x", "cast": True}, 7, 1)
        self.assertEqual(svc.state.notices, [cast.CLOUD_NO_SHADOW])


class LooseTests(unittest.TestCase):
    """The loose-selection look-up (cast.LOOSE), on since a GPU replay of 202 rough selections (0.52)."""

    def setUp(self):
        from test_cast import OBJECT, SHADOW, SIZE, matte, model, picture

        self.OBJECT, self.SHADOW, self.SIZE = OBJECT, SHADOW, SIZE
        self.matte, self.model, self.picture = matte, model, picture
        self.box = matte((120, 50, 240, 190))  # a loose box round the object, 3.5 times its size

    def find(self):
        ask, segment, _asked, described = self.model(names=("red box", "red box"),
                                                     casts={"shadow": [self.matte(self.SHADOW)]})
        return cast.find(self.picture(), self.box, ask, segment), described

    def test_with_the_switch_off_a_loose_box_finds_no_name(self):
        with patch.object(cast, "LOOSE", False):
            found, described = self.find()
        self.assertIsNone(found.mask)
        self.assertEqual(found.looked, "unnamed")
        self.assertFalse(any(" of the " in text for text in described))

    def test_on_by_default_the_object_inside_the_box_stands_for_it(self):
        self.assertTrue(cast.LOOSE)
        found, described = self.find()
        self.assertEqual(found.looked, "found")
        self.assertEqual(found.words, "shadow")
        self.assertIsNotNone(found.outline)
        self.assertEqual(found.mask.getpixel((280, 165)) >= 128, True)  # the shadow outside the box
        self.assertIn("the shadow of the red box", described)

    def test_on_a_speck_or_a_matte_cut_by_the_selection_is_refused(self):
        chosen = self.matte(self.OBJECT)
        self.assertIsNone(cast.inside([self.matte((0, 0, 199, 299))], chosen))  # half outside
        tiny = Image.new("L", self.SIZE)
        ImageDraw.Draw(tiny).rectangle((160, 90, 162, 92), fill=255)
        self.assertIsNone(cast.inside([tiny], chosen))  # under LOOSE_MIN of the selection


class LineTests(unittest.TestCase):
    """canvas_say: what a finished job leaves, and the line on a card."""

    def test_after(self):
        fail = canvas_say.after({"state": "error", "message": "M.", "detail": "D", "actions": ["again"], "tool": "fill",
                                 "serial": 3})
        self.assertEqual((fail["text"], fail["level"], fail["actions"], fail["tool"]),
                         ("M.", "fail", ("again",), "fill"))
        self.assertIsNone(canvas_say.after({"state": "cancelled", "message": outcome.CANCELLED}))
        self.assertIsNone(canvas_say.after({"state": "done", "kind": "select", "message": "Object selected."}))
        said = canvas_say.after({"state": "done", "kind": "select", "tool": "select",
                                 "message": "Object selected. Nothing there matched the description, so it was not "
                                            "used."})
        self.assertEqual(said["level"], "info")
        made = canvas_say.after({"state": "done", "kind": "generate", "tool": "generate", "variations": [],
                                 "notes": [{"text": "Used fal.ai.", "level": "info"},
                                           {"text": "3 pictures made.", "level": "warn"}]})
        self.assertEqual((made["text"], made["more"]), ("3 pictures made.", (("Used fal.ai.", "info"),)))
        self.assertIsNone(canvas_say.after({"state": "done", "kind": "fill", "variations": ["a"], "notes": []}))

    def test_ordered(self):
        notes = [("a", "info"), ("b", "warn"), ("c", "done"), {"text": "d", "level": "warn"}]
        self.assertEqual([t for t, _ in canvas_say.ordered(notes)], ["b", "d", "c", "a"])

    def test_a_line_on_a_card(self):
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        frame = tk.Frame(root)
        frame.pack()
        ws = SimpleNamespace(width=900, dismiss=Mock(), panel=Mock(), sync=Mock(), last_layout=1,
                             bar=SimpleNamespace(watcher=SimpleNamespace(snapshot=lambda: {"document": {"name": "A"}}),
                                                 service=SimpleNamespace(app=SimpleNamespace(open_log_folder=Mock()))))
        again = Mock()
        line = canvas_say.Line(frame, ws, local={"again": again})
        line.show(None)
        self.assertFalse(line.frame.winfo_manager())
        item = canvas_say.told("Studio is not answering.", level="fail", detail="BackendUnavailable: at x",
                               actions=("again", "computer", "log", "box"), document="B")
        line.show(item)
        self.assertTrue(line.frame.winfo_manager())
        self.assertEqual(line.text["text"], "In B: Studio is not answering.")  # its picture is not the one in front
        self.assertEqual(set(line.buttons), {"close", "computer", "log", "again", "details"})  # no box here
        line.buttons["computer"].invoke()
        ws.panel.assert_called_once_with("engine")
        line.buttons["again"].invoke()
        again.assert_called_once()
        line.buttons["log"].invoke()
        ws.bar.service.app.open_log_folder.assert_called_once()
        self.assertIsNone(line.details)
        line.buttons["details"].invoke()
        self.assertIsNotNone(line.details)
        with patch.object(line.frame, "clipboard_clear") as clear, patch.object(line.frame, "clipboard_append") as add:
            line.copy()
        clear.assert_called_once()
        add.assert_called_once_with("BackendUnavailable: at x")
        line.buttons["close"].invoke()
        ws.dismiss.assert_called_once()
        results = canvas_say.Line(frame, ws, panels=False)
        results.show(item)
        self.assertNotIn("computer", results.buttons)


class WorkspaceTests(unittest.TestCase):
    """The workspace keeps a job's line with its tool until it is closed or a run starts."""

    def ws(self, mode="fill"):
        from roodini_photocraft.canvas_bar import Workspace

        ws = Workspace.__new__(Workspace)
        ws.mode, ws.told, ws.said, ws._done_key, ws._was_running = mode, None, None, None, False
        ws.last_layout = None
        ws.sync = Mock()
        ws._drop = Mock()
        ws.bar = SimpleNamespace(service=SimpleNamespace(state=SimpleNamespace(snapshot=lambda: {"serial": 1})))
        return ws

    def test_a_failure_stays_with_its_tool_until_closed_or_a_run(self):
        ws = self.ws()
        error = {"state": "error", "message": "M.", "tool": "fill", "serial": 2, "finished": 5.0}
        ws._follow_job(error)
        self.assertEqual(ws.told_here()["text"], "M.")
        ws._follow_job(error)  # the same failure, looked at again
        self.assertEqual(ws.told_here()["text"], "M.")
        ws.mode = "generate"
        self.assertIsNone(ws.told_here())  # another tool: hidden
        ws.mode = "fill"
        self.assertIsNotNone(ws.told_here())  # and back
        ws._follow_job({"state": "running", "serial": 3})
        self.assertIsNone(ws.told)  # a run clears it
        ws._follow_job({**error, "serial": 3, "finished": 9.0})
        ws.dismiss()
        self.assertIsNone(ws.told)

    def test_two_failures_with_the_same_words_are_two(self):
        ws = self.ws()
        ws._follow_job({"state": "error", "message": "M.", "tool": "fill", "serial": 2, "finished": 5.0})
        ws.dismiss()
        ws._follow_job({"state": "error", "message": "M.", "tool": "fill", "serial": 3, "finished": 6.0})
        self.assertIsNotNone(ws.told_here())

    def test_generates_closing_words_stay_on_its_card(self):
        ws = self.ws("generate")
        ws._follow_job({"state": "done", "kind": "generate", "serial": 2, "variations": [],
                        "notes": [{"text": "3 pictures made.", "level": "info"}]})
        self.assertEqual(ws.told_here()["text"], "3 pictures made.")
        ws._follow_job({"state": "done", "kind": "fill", "tool": "fill", "serial": 3, "variations": ["a"]})
        self.assertIsNone(ws.told)  # a run with results: its card shows them

    def test_tell_puts_a_note_on_the_tool_in_use(self):
        ws = self.ws("remove")
        ws.tell("Kept result 2, the one visible in PhotoCraft.")
        self.assertEqual(ws.told_here()["text"], "Kept result 2, the one visible in PhotoCraft.")

    def test_the_toast_is_amber_lives_by_its_words_and_waits_for_the_pointer(self):
        from roodini_photocraft import canvas_bar
        from roodini_photocraft import canvas_widgets as cw

        made = []

        class FakeCard:
            def __init__(self, ws, name, build):
                self.window = SimpleNamespace(bindings={})
                self.window.bind = lambda event, fn, add=None: self.window.bindings.__setitem__(event, fn)
                self.labels = []
                made.append(self)
                self.name = name

        ws = self.ws()
        ws.active, ws.width, ws.toast = True, 1000, None
        labels = []
        with patch.object(canvas_bar, "Card", FakeCard), \
                patch.object(cw, "label", lambda row, text, color=None, **_: labels.append(color) or Mock()), \
                patch.object(cw, "frame", Mock()), patch.object(cw, "button", Mock()):
            ws.notice("word " * 40)
            made[0].labels = labels
        self.assertGreaterEqual(ws.toast_until - time.monotonic(), 15)
        made[0].window.bindings["<Enter>"](None)
        self.assertTrue(ws.toast_held)
        made[0].window.bindings["<Leave>"](None)
        self.assertFalse(ws.toast_held)

    def test_where_the_docked_line_and_the_toast_go(self):
        bounds = (0, 0, 1600, 900)
        sizes = {"remove": (420, 120), "fill": (700, 200)}
        points = {"remove": (1100, 700), "fill": (450, 600)}
        x, y = canvas_layout.floating(bounds, (300, 60), "panel:said", {}, sizes, points)
        self.assertLessEqual(y + 60, 700)
        self.assertEqual(x + 300, 1100 + 420)
        _nx, ny = canvas_layout.floating(bounds, (300, 40), "panel:notice", {}, sizes, points)
        self.assertLessEqual(ny + 40, 600)
        self.assertIn("said", canvas_layout.PANELS)


if __name__ == "__main__":
    unittest.main()
