# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4, start: #27 "A first start that leads somewhere".

On a computer without OpenFill's AI engine the setup card opens by itself once and says what is missing; with an
engine and no model it offers one or two models that suit this computer with one button; the toolbars never say
"ready" before OpenFill has looked, and a start shows a small window at once. Withdrawn windows, stand-in services,
no network, no downloads (every queue is a mock)."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

from openfill_photocraft import canvas_start, engine_link, scale, starting, ui  # noqa: E402

from openfill import hardware  # noqa: E402
from openfill.backend import ModelMissing  # noqa: E402
from openfill.config import Settings  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Tk tests skip
    tk = None

GB = 1024**3


def entry(model_id, family, size_gb, min_vram, arch):
    return SimpleNamespace(id=model_id, family=family, total_size=int(size_gb * GB), min_vram_gb=min_vram, arch=arch,
                           files=())


ENTRIES = [
    entry("lama-big", "lama", 0.2, 2, "inpaint_model"),
    entry("mat-places512", "mat", 0.12, 2, "inpaint_model"),
    entry("dreamshaper-8-inpainting", "sd15-inpaint", 2.1, 4, "sd15"),
    entry("realvisxl-v5", "sdxl", 6.9, 8, "sdxl"),
    entry("flux1-fill-dev", "flux-fill", 29.3, 16, "flux"),
]
CAPS = {"lama-big": ["remove"], "mat-places512": ["remove"], "flux1-fill-dev": ["fill", "expand"]}


def row(model_id, *, installed=False, status=""):
    e = next(x for x in ENTRIES if x.id == model_id)
    return {"id": model_id, "name": model_id.replace("-", " ").title() + " (details)", "installed": installed,
            "runnable": True, "missing_models": [], "missing_nodes": [], "partial": False,
            "capabilities": CAPS.get(model_id, ["fill", "expand", "txt2img"]), "bytes": e.total_size,
            "size": f"{e.total_size / GB:.1f} GB", "statusText": status}


def rows(**installed):
    return [row(e.id, installed=installed.get(e.id.replace("-", "_"), False)) for e in ENTRIES]


def own_bar(facts, *, remote=False, tab="fill"):
    bar = Mock()
    bar.tab.get.return_value = tab
    bar.refresher.get.return_value = facts
    bar.refresher.hw = None
    bar.service.app.settings = Settings(remote_fibo=remote)
    bar.service.app.catalog = ENTRIES
    bar.service.app_for.return_value = bar.service.app
    bar.service.busy.return_value = False
    bar.service.layers = []
    bar.call_soon.side_effect = lambda fn, *args: fn(*args)
    bar.prefs = {}
    return bar


class Now:
    """threading.Thread whose start runs its target at once (canvas_start.get, in order)."""

    def __init__(self, target=None, **_kwargs):
        self.target = target

    def start(self):
        self.target()


# The toolbars before their first look ----------------------------------------------------------------------------


class FirstLookTests(unittest.TestCase):
    def service(self, engine=""):
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        return SimpleNamespace(engine=engine, app_for=lambda mode: app)

    def test_before_the_first_look_own_engine_says_starting_not_ready(self):
        state = engine_link.tool_state(self.service(), "edit", {})
        self.assertEqual((state.state, state.words, state.live), (engine_link.STARTING, "starting…", True))
        self.assertEqual(state.sentence, engine_link.OWN_LOOKING)
        self.assertEqual(engine_link.tool_state(self.service(), "remove", {}).words, "starting…")

    def test_after_the_look_or_for_another_tool_as_before(self):
        self.assertEqual(engine_link.tool_state(self.service(), "edit", {"comfy_ok": True, "rows": []}).state,
                         engine_link.READY)
        self.assertEqual(engine_link.tool_state(self.service(), "edit", None).state, engine_link.READY)
        self.assertEqual(engine_link.tool_state(self.service(), "edit", {"comfy_ok": False}).words, "not installed")
        self.assertEqual(engine_link.tool_state(self.service("ready"), "edit", {}).state, engine_link.READY)
        self.assertEqual(engine_link.tool_state(self.service("starting"), "edit", {}).sentence,
                         engine_link.OWN_SENTENCES[engine_link.STARTING])
        self.assertEqual(engine_link.tool_state(self.service(), "select", {}).state, engine_link.READY)


# What is missing, and what to start with ---------------------------------------------------------------------------


class NeedsTests(unittest.TestCase):
    def test_engine_models_or_nothing(self):
        self.assertEqual(canvas_start.needs_setup(own_bar({"comfy_ok": False})), canvas_start.ENGINE)
        self.assertEqual(canvas_start.needs_setup(own_bar({"comfy_ok": True, "rows": rows()})), canvas_start.MODELS)
        self.assertEqual(canvas_start.needs_setup(own_bar({"comfy_ok": True, "rows": rows(lama_big=True)})), "")

    def test_not_while_unknown_or_on_another_computer(self):
        for facts in ({}, {"comfy_ok": True, "rows": rows(), "cached": True}, {"error": "x", "comfy_ok": False},
                      {"comfy_ok": False, "remote": True}):
            with self.subTest(facts=facts):
                self.assertEqual(canvas_start.needs_setup(own_bar(facts)), "")
        self.assertEqual(canvas_start.needs_setup(own_bar({"comfy_ok": False}, remote=True)), "")
        self.assertEqual(canvas_start.needs_setup(own_bar({"comfy_ok": False}, tab="select")), "")
        routed = own_bar({"comfy_ok": False})
        routed.service.app_for.return_value = Mock()
        self.assertEqual(canvas_start.needs_setup(routed), "")

    def test_two_starters_that_fit_this_computer_in_plain_words(self):
        bar = own_bar({"comfy_ok": True, "rows": rows()})
        bar.refresher.hw = hardware.Hardware("RTX", 8 * GB, 32 * GB, 100 * GB, "Windows 11", "nvml", None, "nvidia")
        picked = canvas_start.starters(bar)
        self.assertEqual([r["id"] for r in picked], ["lama-big", "dreamshaper-8-inpainting"])
        self.assertEqual([canvas_start.plain_name(r) for r in picked],
                         ["LaMa · removes objects, fast", "DreamShaper 8 · new pictures, edits and Expand"])
        # 2 GB free: DreamShaper does not fit, so the other small remover comes instead.
        bar.refresher.hw = hardware.Hardware("RTX", 8 * GB, 32 * GB, 2 * GB, "Windows 11", "nvml", None, "nvidia")
        self.assertEqual([r["id"] for r in canvas_start.starters(bar)], ["lama-big", "mat-places512"])
        bar.refresher.hw = None  # not detected yet: the usual two
        self.assertEqual(len(canvas_start.starters(bar)), 2)

    def test_the_graphics_card_is_read_also_when_the_last_run_named_it(self):
        # Live (round 4): from the second start on, bar-models.json had the hardware line, look() skipped
        # hardware.detect, Refresher.hw stayed None, and the setup card offered Select's INT8 model on a 32 GB card.
        from openfill_photocraft import bar as bar_module

        r = bar_module.Refresher.__new__(bar_module.Refresher)
        r.hw, r._hw_tried, r._preflight = None, False, None
        r._hardware, r._vendor = "RTX 5090 · 32 GB VRAM", "nvidia"  # what _load_cache gives from the last run
        app = Mock()
        app.settings = Settings(remote_fibo=False)
        app.model_rows.return_value = []
        app.task_status.return_value = {}
        app.server.pending_tasks.return_value = []
        app.active_model_id.return_value = ""
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        card = hardware.Hardware("RTX 5090", 32 * GB, 64 * GB, 100 * GB, "Windows 11", "nvml", None, "nvidia")
        with patch("openfill.config.comfy_layout", return_value={"python": "p"}), \
                patch("openfill.hardware.detect", return_value=card) as detect:
            r.look(app)
            r.look(app)
        self.assertIs(r.hw, card)
        detect.assert_called_once()  # once per run, not at every look

    def test_a_model_without_plain_words_gets_its_short_name_and_tools(self):
        self.assertEqual(canvas_start.plain_name({"id": "x", "name": "Painter XL (fp16, patch) - big",
                                                  "capabilities": ["txt2img", "fill"]}),
                         "Painter XL · new pictures, edits")

    def test_one_press_queues_each_model_with_its_parts(self):
        bar = own_bar({"comfy_ok": True, "rows": rows()})
        app = bar.service.app
        said = []
        with patch.object(canvas_start.threading, "Thread", Now):
            canvas_start.get(bar, ("lama-big", "dreamshaper-8-inpainting"), said.append)
        self.assertEqual([c[0] for c in app.method_calls if c[0].startswith("queue")],
                         ["queue_node_install", "queue_download", "queue_node_install", "queue_download"])
        self.assertEqual(said, [""])
        app.queue_download.side_effect = ModelMissing("not enough disk space for 'LaMa': needs 0.2 GB, 0.1 GB free")
        with patch.object(canvas_start.threading, "Thread", Now):
            canvas_start.get(bar, ("lama-big",), said.append)
        self.assertEqual(said[-1], "not enough disk space for 'LaMa': needs 0.2 GB, 0.1 GB free")
        app.queue_download.side_effect = OSError("http://secret:8188 refused")
        with patch.object(canvas_start.threading, "Thread", Now):
            canvas_start.get(bar, ("lama-big",), said.append)
        self.assertEqual(said[-1], canvas_start.NOT_STARTED)

    def test_no_model_lines_never_wait_forever(self):
        own = SimpleNamespace(name="This computer", remote=False)
        self.assertEqual(canvas_start.no_models_line(own_bar({}), own), "Looking for models on this computer…")
        self.assertEqual(canvas_start.no_models_line(own_bar({"comfy_ok": True, "rows": rows()}), own),
                         canvas_start.NO_MODEL)
        self.assertEqual(canvas_start.no_models_line(own_bar({"comfy_ok": True, "rows": rows(lama_big=True)}), own),
                         canvas_start.NO_MODEL_HERE)
        studio = SimpleNamespace(name="Studio", remote=True)
        self.assertEqual(canvas_start.no_models_line(own_bar({"comfy_ok": True, "rows": []}, remote=True), studio),
                         "Studio has no model for this tool. Choose another computer, or add a model on Studio.")
        for line in (canvas_start.NO_MODEL, canvas_start.NO_MODEL_HERE, canvas_start.LOOKING):
            self.assertNotIn("Waiting", line)


# The setup card ----------------------------------------------------------------------------------------------------


def children(frame):
    for widget in frame.winfo_children():
        yield widget
        yield from children(widget)


@unittest.skipIf(tk is None, "Tk not installed")
class SetupCardTests(unittest.TestCase):
    def setUp(self):
        from openfill_photocraft import canvas_engine as ce

        self.ce = ce
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda _type, value, tb: self.errors.append(value)
        pre = {"blocked": False, "folder": "C:/OpenFill", "size": "about 1.9 GB"}
        self.facts = {"comfy_ok": False, "preflight": pre}
        self.bar = bar = own_bar(self.facts)
        bar.fonts = ui.fonts(self.root)
        self.service = bar.service
        self.service.app.settings.comfy_dir = ""
        self.service.routes.describe.return_value = {"enabled": False, "routes": {}, "shared": "Local", "choices": []}
        ws = SimpleNamespace(mode="fill", width=1280, height=720, panel=Mock(), notice=Mock())
        self.card = SimpleNamespace(bar=bar, body=tk.Frame(self.root, bg=ce.cw.BG), ws=ws, close=Mock())
        self.card.body.pack()

    def dispose(self):
        self.root.update_idletasks()
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)
        ui._cache.clear()
        ui.FONTS = None
        self.root.destroy()
        self.assertEqual(self.errors, [])

    def texts(self):
        return [w.cget("text").strip() for w in children(self.card.body) if isinstance(w, (tk.Label, tk.Button))]

    def find(self, text):
        return next(w for w in children(self.card.body) if isinstance(w, tk.Button) and w.cget("text").strip() == text)

    def measure(self):
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 425)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 590)

    def test_without_an_engine_it_says_so_and_offers_the_download_first(self):
        refresh = self.ce.local_engine(self.card)
        self.measure()
        texts = self.texts()
        self.assertIn(canvas_start.TITLE, texts)
        self.assertIn(canvas_start.HEADLINE, texts)
        self.assertIn(canvas_start.THEN_MODELS, texts)
        download = self.find("Download the AI engine (about 1.9 GB)")
        self.assertEqual(download.cget("bg"), self.ce.cw.MINT)  # the bright one, not Save
        self.assertNotEqual(self.find("Save settings").cget("bg"), self.ce.cw.MINT)
        with patch.object(self.ce.threading, "Thread") as thread:
            download.invoke()
            thread.call_args.kwargs["target"]()
        self.service.setup_comfy.assert_called_once()
        self.facts["setup"] = {"text": "Downloading 12%", "fraction": 0.1}
        refresh()
        self.assertIn("Downloading 12%", self.texts())

    def test_i_already_have_comfyui_uses_the_folder_at_once(self):
        self.ce.local_engine(self.card)
        with patch.object(self.ce.filedialog, "askdirectory", return_value="D:/ComfyUI"):
            self.find(canvas_start.EXISTING).invoke()
        self.service.app.use_comfy_dir.assert_called_once_with("D:/ComfyUI")
        self.card.close.assert_called_once()

    def test_a_computer_that_cannot_download_still_leads(self):
        self.facts["preflight"] = {"blocked": True, "text": "Download ComfyUI only sets up the Windows build."}
        self.ce.local_engine(self.card)
        self.assertIn(canvas_start.HEADLINE, self.texts())
        self.find("How to install")
        self.find(canvas_start.EXISTING)

    def test_with_an_engine_and_no_model_one_button_gets_both(self):
        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows())
        refresh = self.ce.local_engine(self.card)
        self.measure()
        texts = self.texts()
        self.assertIn("Start here: two free models that suit this computer.", texts)
        self.assertIn("LaMa · removes objects, fast", texts)
        self.assertNotIn(canvas_start.HEADLINE, texts)
        with patch.object(canvas_start.threading, "Thread", Now):
            self.find("Get both (2.3 GB)").invoke()
        app = self.service.app
        self.assertEqual([c.args[0] for c in app.queue_download.call_args_list],
                         ["lama-big", "dreamshaper-8-inpainting"])
        self.facts["rows"] = [dict(r, statusText="Downloading 40%") if r["id"] == "lama-big" else r for r in rows()]
        refresh()
        self.assertIn("Downloading 40%", self.texts())
        self.assertIn(canvas_start.GETTING, self.texts())
        self.facts["rows"] = rows(lama_big=True, dreamshaper_8_inpainting=True)
        refresh()
        self.assertIn(canvas_start.READY_LINE, self.texts())

    def test_set_up_engine_needs_no_block(self):
        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows(lama_big=True))
        self.ce.local_engine(self.card)
        texts = self.texts()
        self.assertIn("AI engine on this computer", texts)
        self.assertFalse([t for t in texts if t.startswith(("Start here", "Get both"))])

    def test_the_models_card_offers_the_same_start(self):
        self.facts.clear()
        self.facts.update(comfy_ok=True, rows=rows())
        refresh = self.ce._local_models(self.card, self.card.body)
        refresh()
        self.find("Get both (2.3 GB)")


# The toolbars: the card by itself, once; the Computer bar's way there ------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        import test_canvas_bar as canvas

        fixture = self.fixture = canvas.CanvasTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.bar, self.ws, self.service = fixture.bar, fixture.canvas, fixture.service
        self.service.app.settings.remote_fibo = False
        self.service.engine = ""
        self.facts = self.bar.refresher.get.return_value
        self.facts.clear()
        self.facts.update(comfy_ok=False)

    def tearDown(self):
        del self.bar, self.ws, self.service, self.fixture

    def test_the_setup_card_opens_by_itself_once_for_each_need(self):
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "local_engine")
        self.assertEqual(self.bar.prefs[canvas_start.OFFERED], [canvas_start.ENGINE])
        self.assertIn(canvas_start.OFFERED, self.bar.settings_file.read_text(encoding="utf-8"))
        self.ws.side.close()
        self.ws.sync()
        self.assertIsNone(self.ws.side)  # closed is closed
        self.facts.update(comfy_ok=True, rows=rows(), models={})
        self.ws.sync()
        self.assertEqual(self.ws.side_key, "local_engine")  # the engine came: now the models
        self.assertEqual(self.bar.prefs[canvas_start.OFFERED], [canvas_start.ENGINE, canvas_start.MODELS])
        self.ws.side.close()
        self.ws.sync()
        self.assertIsNone(self.ws.side)

    def test_not_while_a_job_runs_nor_on_a_shared_computer(self):
        self.service.busy.return_value = True
        self.ws.sync()
        self.assertIsNone(self.ws.side)
        self.service.busy.return_value = False
        self.service.app.settings.remote_fibo = True
        self.ws.sync()
        self.assertNotEqual(self.ws.side_key, "local_engine")

    def test_the_computer_bar_leads_to_setup(self):
        from openfill_photocraft import canvas_engine

        self.bar.prefs[canvas_start.OFFERED] = [canvas_start.ENGINE]
        self.ws.sync()
        state = self.ws.strips["engine"].state
        self.assertEqual(state.status, "not installed")
        self.assertTrue(state.engine_tip.endswith(canvas_start.CLICK))
        menu = tk.Menu(self.bar.root, tearoff=False)
        canvas_engine.engine_menu(self.ws, menu, lambda fn: fn)
        self.assertEqual(menu.entrycget(0, "label"), canvas_start.MENU)
        with patch.object(self.ws, "panel") as panel:
            menu.invoke(0)
        panel.assert_called_once_with("local_engine")

    def test_edit_says_no_model_instead_of_waiting(self):
        self.bar.prefs[canvas_start.OFFERED] = [canvas_start.ENGINE, canvas_start.MODELS]
        self.facts.update(comfy_ok=True, rows=rows(), models={})
        self.ws.navigate("fill")
        self.ws.sync()
        labels = [" ".join(w.cget("text").split()) for w in self.fixture._widgets(self.ws.main.body, tk.Label)]
        self.assertTrue(any(canvas_start.NO_MODEL in text for text in labels), labels)
        self.assertFalse(any("Waiting for models" in text for text in labels))


# The window at once ------------------------------------------------------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class SplashTests(unittest.TestCase):
    def setUp(self):
        aware = patch.object(scale, "screen_aware", return_value=False)
        aware.start()
        self.addCleanup(aware.stop)
        self.addCleanup(starting.close)

    def test_it_shows_draws_and_goes(self):
        if not starting.show():
            raise unittest.SkipTest("Tk needs a display")
        root = starting._current
        texts = [w.cget("text") for w in root.winfo_children()]
        self.assertEqual(texts, [starting.TEXT, starting.DETAIL])
        self.assertTrue(starting.show())  # one at a time
        self.assertIs(starting._current, root)
        starting.wait(0.05)
        starting.close()
        starting.close()
        self.assertFalse(starting.showing())

    def test_without_a_display_the_start_goes_on(self):
        with patch("tkinter.Tk", side_effect=tk.TclError("no display")):
            self.assertFalse(starting.show())
        self.assertFalse(starting.showing())
        starting.wait(0.01)

    def main(self, *, argv=(), running=None):
        from openfill_photocraft import __main__ as start

        seen = {}

        class Stop(BaseException):  # past the launcher's own "no OpenFill window" fallback
            pass

        class TTY(io.StringIO):
            def isatty(self):
                return True

        def bridge(*_args, **_kwargs):
            seen["at bridge"] = starting.showing()
            if "--no-bar" in argv:
                raise Stop  # the page alone would wait for PhotoCraft to close
            return Mock(profile=Path(folder))

        def bar(*_args, **_kwargs):
            seen["at bar"] = starting.showing()
            raise Stop

        def over(*_args):
            seen["at hand-over"] = starting.showing()
            return 0

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = tmp.name
        (Path(folder) / "control.token").write_text("token", encoding="utf-8")
        process = Mock()
        process.poll.return_value = None
        shown = Mock(wraps=starting.show)
        # An ExitStack, not one with-statement: Python 3.10 allows at most 20 nested blocks in a function.
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(start, "default_profile", return_value=Path(folder)))
            stack.enter_context(patch.object(start, "find_photocraft", return_value=["photocraft"]))
            stack.enter_context(patch.object(start, "running_companion", return_value=running))
            stack.enter_context(patch.object(start, "hand_over", side_effect=over))
            stack.enter_context(patch.object(start, "port_open", side_effect=[False, False] + [True] * 10))
            stack.enter_context(patch.object(start, "plain_photocraft_running", return_value=False))
            stack.enter_context(patch.object(start, "launch", return_value=process))
            stack.enter_context(patch.object(start, "ControlClient"))
            stack.enter_context(patch.object(start, "PhotoCraftBridge", side_effect=bridge))
            stack.enter_context(patch.object(starting, "show", shown))
            stack.enter_context(patch("openfill_photocraft.service.Service"))
            stack.enter_context(patch("openfill_photocraft.web.Api"))
            stack.enter_context(patch("openfill_photocraft.web.serve", return_value=(Mock(), "http://127.0.0.1:1/?key=k")))
            stack.enter_context(patch("openfill_photocraft.menu.Watcher"))
            stack.enter_context(patch("openfill_photocraft.bar.Bar", side_effect=bar))
            stack.enter_context(patch("openfill_photocraft.comfy_connection.ensure_connection"))
            stack.enter_context(patch.dict("os.environ", {"OPENFILL_NO_BROWSER": "1"}))
            stack.enter_context(patch("sys.stdout", new=TTY()))
            stack.enter_context(patch("sys.stderr", new=TTY()))
            try:
                start.main(list(argv))
            except Stop:
                pass
        return seen, shown

    def test_a_start_shows_it_until_the_toolbars_are_made(self):
        seen, shown = self.main()
        shown.assert_called_once()
        if seen.get("at bridge") is False:
            raise unittest.SkipTest("Tk needs a display")
        self.assertEqual(seen, {"at bridge": True, "at bar": False})
        self.assertFalse(starting.showing())

    def test_none_without_toolbars_and_none_while_handing_over(self):
        _seen, shown = self.main(argv=["--no-bar"])
        shown.assert_not_called()
        seen, shown = self.main(running={"pid": 1, "base": "http://127.0.0.1:1", "key": "k"})
        self.assertEqual(seen, {"at hand-over": False})
        self.assertFalse(starting.showing())

    def test_a_message_box_takes_its_place(self):
        from openfill_photocraft import __main__ as start

        if not starting.show():
            raise unittest.SkipTest("Tk needs a display")

        class TTY(io.StringIO):
            def isatty(self):
                return True

        with patch("sys.stderr", new=TTY()):
            start.tell("OpenFill", "PhotoCraft was not found.")
        self.assertFalse(starting.showing())


if __name__ == "__main__":
    unittest.main()
