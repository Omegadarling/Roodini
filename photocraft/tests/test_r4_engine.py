# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Round 4, engine: the artist's decision on #27, "Upgrade ComfyUI to v0.45.0 and add the Select model".

The ComfyUI that OpenFill downloads is v0.45.0 from Comfy-Org (the first with the WeVisOne-VL Detect node), the
catalog has the Select model in two sizes picked by this computer's graphics card, Manage models offers it in Select,
the setup card offers it after the starters, and a computer that cannot run Select says what to do. No network, no
downloads: every queue is a mock, and Tk windows stay withdrawn."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-openfill"), str(ROOT / "photocraft" / "tests")]

from openfill_photocraft import bar as bar_module  # noqa: E402
from openfill_photocraft import canvas_start, modelinfo, names, outcome, scale, ui, wevisone  # noqa: E402
from test_r4_start import ENTRIES, Now, children, entry, own_bar, rows  # noqa: E402

from openfill import catalog as cat  # noqa: E402
from openfill import comfy_setup, hardware  # noqa: E402
from openfill.config import Settings, supported_modes  # noqa: E402

try:
    import tkinter as tk
except ImportError:  # pragma: no cover - the Tk tests skip
    tk = None

GB = 1024**3
INT8, BF16 = "wevisone-vl-2b-int8", "wevisone-vl-2b-bf16"
SELECT_SIZES = {INT8: 2890564784, BF16: 4921649608}
SELECT_ENTRIES = [entry(INT8, "", SELECT_SIZES[INT8] / GB, 4, "wevisone"),
                  entry(BF16, "", SELECT_SIZES[BF16] / GB, 8, "wevisone")]


def select_row(model_id, *, installed=False, status="", partial=False):
    size = SELECT_SIZES[model_id]
    return {"id": model_id, "name": f"WeVisOne-VL 2B {model_id[-4:].upper()} - finds objects for Select",
            "installed": installed, "runnable": False, "missing_models": [], "missing_nodes": [], "partial": partial,
            "capabilities": ["select"], "bytes": size, "size": cat.human_size(size), "statusText": status,
            "template": ""}


def select_bar(facts, **kwargs):
    bar = own_bar(facts, **kwargs)
    bar.service.app.catalog = ENTRIES + SELECT_ENTRIES
    return bar


def card_hw(vram_gb, disk_gb=100):
    return hardware.Hardware("RTX", int(vram_gb * GB), 32 * GB, int(disk_gb * GB), "Windows 11", "nvml", None, "nvidia")


# The ComfyUI download ------------------------------------------------------------------------------------------------


class ManifestTests(unittest.TestCase):
    def test_v0_45_0_from_comfy_org_with_its_published_digests(self):
        m = comfy_setup.load_manifest()
        self.assertEqual(m.version, "v0.45.0")
        self.assertEqual(m.release_page, "https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.45.0")
        base = "https://github.com/Comfy-Org/ComfyUI/releases/download/v0.45.0/"
        self.assertEqual((m.archive_name, m.archive_url, m.archive_size, m.archive_sha256),
                         ("ComfyUI_windows_portable_nvidia.7z", base + "ComfyUI_windows_portable_nvidia.7z", 2071479423,
                          "60c12e8c7af778047ad0413722dd3dc0f6ca773a41cbf5cb229ee9bc92c44a6f"))
        older = m.for_older_gpus()
        self.assertEqual((older.archive_url, older.archive_size, older.archive_sha256),
                         (base + "ComfyUI_windows_portable_nvidia_cu126.7z", 1962803660,
                          "e7d1be2bd81deec3f46a89e29b8c6826f45c05609f29d6681d7876f687d69d29"))
        amd = m.for_amd()
        self.assertEqual((amd.archive_url, amd.archive_size, amd.archive_sha256),
                         (base + "ComfyUI_windows_portable_amd.7z", 1688825308,
                          "636f41a1975ad40cf226868ae06a62f7f5bb157532cc10cf3475ff54547e063e"))
        # The nvidia build's unpacked size was measured live (4671545606 bytes with the node pack and opencv):
        # the manifest keeps a small margin over it. The AMD one is still an estimate that grows with its archive.
        self.assertTrue(4671545606 < m.unpacked_bytes <= 4671545606 * 1.1, m.unpacked_bytes)
        self.assertGreaterEqual(amd.unpacked_bytes, 6153559583 * 1688825308 // 1621312076)
        self.assertEqual(m.amd_instructions, "https://github.com/Comfy-Org/ComfyUI#amd-gpus-windows-rocm-100")
        # The pinned node and package were checked against v0.45.0 and stay.
        self.assertEqual([n.commit for n in m.nodes], ["5b7681746fe19e563113d27366ba85236bc1ba5b"])
        self.assertEqual(m.pip, ("opencv-python-headless==5.0.0.93",))
        self.assertEqual(comfy_setup.download_notice(m), "about 1.9 GB")

    def test_only_comfyuis_own_releases_old_address_or_new(self):
        raw = {"comfyui": {"folder": "ComfyUI_windows_portable", "asset": {
            "name": "a.7z", "size": 1, "sha256": "0" * 64,
            "url": "https://github.com/comfyanonymous/ComfyUI/releases/download/v0.39.0/a.7z"}}}
        self.assertTrue(comfy_setup.parse_manifest(raw).archive_url.startswith("https://github.com/comfyanonymous/"))
        raw["comfyui"]["asset"]["url"] = "https://github.com/Comfy-Org/ComfyUI/releases/download/v0.45.0/a.7z"
        self.assertTrue(comfy_setup.parse_manifest(raw).archive_url.startswith("https://github.com/Comfy-Org/"))
        raw["comfyui"]["asset"]["url"] = "https://github.com/someone/ComfyUI/releases/download/v0.45.0/a.7z"
        with self.assertRaises(comfy_setup.SetupError):
            comfy_setup.parse_manifest(raw)

    def test_manual_install_pages_point_at_comfy_org(self):
        for url in (comfy_setup.MANUAL_INSTALL_MAC, comfy_setup.MANUAL_INSTALL_LINUX,
                    comfy_setup.MANUAL_INSTALL_LINUX_AMD):
            self.assertTrue(url.startswith("https://github.com/Comfy-Org/ComfyUI#"), url)


# The Select model in the catalog -------------------------------------------------------------------------------------


class CatalogTests(unittest.TestCase):
    def test_both_sizes_pinned_with_their_hashes_where_select_finds_them(self):
        entries = {e.id: e for e in cat.load_catalog()}
        expected = {INT8: ("wevisone_vl_2b_int8_convrot.safetensors",
                           "88f3b1be21ff0828f20f0a711a14e00c55f401bceafad3c8943b7ce2c577a03e", 4),
                    BF16: ("wevisone_vl_2b_bf16.safetensors",
                           "14a5ce99f40777fd5f6583502321feedccbc234cd00893db9031d4d8cd595b12", 8)}
        for model_id, (name, sha, vram) in expected.items():
            with self.subTest(model_id=model_id):
                e = entries[model_id]
                self.assertEqual((e.capabilities, e.tier, e.template, e.runnable, e.gated), (("select",), "select",
                                                                                            None, False, False))
                (f,) = e.files
                self.assertEqual((f.dest, f.size, f.sha256), (f"text_encoders/{name}", SELECT_SIZES[model_id], sha))
                self.assertEqual(f.url, "https://huggingface.co/Comfy-Org/WeVisOne-VL/resolve/"
                                        f"135355350443103e34089dd39264fe0651691929/text_encoders/{name}")
                self.assertTrue(wevisone.MODEL.fullmatch(f.filename))  # the name encoder() looks for
                self.assertEqual(e.min_vram_gb, vram)
                self.assertEqual(e.license_name, "Apache-2.0")

    def test_never_a_tool_model_nor_a_starter(self):
        entries = cat.load_catalog()
        ids = {e.id for e in cat.runnable_installed(entries, Path("."), None, "remove")}
        self.assertFalse(ids & {INT8, BF16})
        self.assertEqual(supported_modes(["select"], remote=False), ["select"])
        self.assertEqual(supported_modes(["fill"], remote=False), ["edit", "remove"])
        self.assertEqual(cat.recommended([select_row(INT8)], limit=2), [])
        with self.assertRaises(cat.CatalogError):
            cat.parse_catalog({"models": [{"id": "x", "tier": "select", "capabilities": ["segment"], "arch": "wevisone",
                                           "source_type": "first-party", "license": {"name": "a", "url": "b"},
                                           "files": []}]})

    def test_its_detail_line_says_what_it_does(self):
        self.assertEqual(modelinfo.model_detail(select_row(INT8), "Used by other models"),
                         "Select · finds the object you click, box or describe · 2.7 GB")


class ChoiceTests(unittest.TestCase):
    def choice(self, hw, select_rows):
        bar = select_bar({"comfy_ok": True, "rows": rows() + select_rows})
        bar.refresher.hw = hw
        found = canvas_start.select_choice(bar)
        return found and found["id"]

    def test_by_the_graphics_card_int8_for_smaller_or_unknown_ones(self):
        both = [select_row(INT8), select_row(BF16)]
        self.assertEqual(self.choice(card_hw(8), both), BF16)
        self.assertEqual(self.choice(card_hw(12), both), BF16)
        self.assertEqual(self.choice(card_hw(6), both), INT8)
        self.assertEqual(self.choice(None, both), INT8)

    def test_nothing_when_one_is_there_or_coming_and_the_part_downloaded_first(self):
        self.assertIsNone(self.choice(card_hw(8), [select_row(INT8, installed=True), select_row(BF16)]))
        self.assertIsNone(self.choice(card_hw(8), [select_row(INT8, status="Downloading 3%"), select_row(BF16)]))
        self.assertEqual(self.choice(card_hw(8), [select_row(INT8, partial=True), select_row(BF16)]), INT8)
        self.assertIsNone(self.choice(card_hw(8), []))


# What Select says on a computer that cannot run it -------------------------------------------------------------------


class FakeClient:
    def __init__(self, nodes=("WeVisOneDetect",), encoders=()):
        self.nodes, self.encoders = nodes, encoders

    def object_info(self, name):
        return {name: {}} if name in self.nodes else {}

    def combo_options(self, _node, _field):
        return list(self.encoders)


def local_app():
    return SimpleNamespace(settings=SimpleNamespace(remote_fibo=False))


def remote_app():
    return SimpleNamespace(settings=SimpleNamespace(remote_fibo=True), source_label=lambda: "Studio")


class SelectMissingTests(unittest.TestCase):
    def test_the_engine_says_which_part_is_missing(self):
        with self.assertRaises(wevisone.SelectModelMissing) as old:
            wevisone.encoder(FakeClient(nodes=()))
        self.assertEqual(old.exception.need, wevisone.ENGINE)
        self.assertIn("0.45", str(old.exception))
        with self.assertRaises(wevisone.SelectModelMissing) as bare:
            wevisone.encoder(FakeClient())
        self.assertEqual(bare.exception.need, wevisone.MODEL_FILE)
        self.assertEqual(wevisone.encoder(FakeClient(encoders=["wevisone_vl_2b_int8_convrot.safetensors"])),
                         "wevisone_vl_2b_int8_convrot.safetensors")
        with self.assertRaises(wevisone.SelectModelMissing) as words:
            wevisone.questions(FakeClient(nodes=()), "x")
        self.assertEqual(words.exception.need, wevisone.ENGINE)
        self.assertIsInstance(old.exception, ValueError)
        self.assertEqual(wevisone.SelectModelMissing("old words").need, "")

    def test_this_computer_says_what_to_do(self):
        told = outcome.explain(wevisone.SelectModelMissing("x", wevisone.MODEL_FILE), tool="select", app=local_app())
        self.assertEqual((told.text, told.actions), (outcome.SELECT_NO_MODEL, ("models",)))
        told = outcome.explain(wevisone.SelectModelMissing("x", wevisone.ENGINE), tool="select", app=local_app())
        self.assertEqual(told.actions, ("computer",))
        self.assertTrue(told.text.startswith("The AI engine on this computer is too old for Select: it needs ComfyUI "
                                             "0.45 or newer."))
        self.assertIn("update_comfyui_stable.bat", told.text)

    def test_another_computer_says_what_to_do_there(self):
        told = outcome.explain(wevisone.SelectModelMissing("x", wevisone.ENGINE), tool="select", app=remote_app())
        self.assertEqual(told.text, "Studio cannot run Select: its ComfyUI is too old. Update it there to version 0.45 "
                                    "or newer, or choose another computer for Select.")
        told = outcome.explain(wevisone.SelectModelMissing("x", wevisone.MODEL_FILE), tool="select", app=remote_app())
        self.assertEqual(told.text, "Studio cannot run Select: its model for Select is missing. Add it on Studio, or "
                                    "choose another computer for Select.")
        told = outcome.explain(wevisone.SelectModelMissing("x"), tool="select", app=remote_app())
        self.assertEqual(told.text, outcome.SELECT_CANNOT.format(name="Studio"))
        self.assertEqual(told.actions, ("computer",))
        helper = SimpleNamespace(settings=SimpleNamespace(remote_fibo=False), selection_helper=True)
        told = outcome.explain(wevisone.SelectModelMissing("x", wevisone.MODEL_FILE), tool="select", app=helper)
        self.assertTrue(told.text.startswith("The local selection engine cannot run Select"))


# Select's facts on the toolbars --------------------------------------------------------------------------------------


class Stop(Exception):
    pass


class SelectFactsTests(unittest.TestCase):
    def refresher(self, app):
        r = bar_module.Refresher.__new__(bar_module.Refresher)
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: app)
        r.look = Mock(return_value={"comfy_ok": True, "rows": [*rows(), select_row(INT8), select_row(BF16)],
                                    "models": {"fill": [("x", "X")]}, "current": {"model_id": INT8},
                                    "pending": [], "download": {"id": INT8, "name": "W", "fraction": 0.1}})
        return r

    def test_own_engine_shows_only_selects_models_and_their_download(self):
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        facts = self.refresher(app).select_look(app)
        self.assertEqual([row["id"] for row in facts["rows"]], [INT8, BF16])
        self.assertEqual((facts["models"], facts["hardware"], facts["comfy_ok"]), ({}, "WeVisOne-VL", True))
        self.assertEqual(facts["download"]["id"], INT8)

    def test_elsewhere_or_on_failure_as_before(self):
        before = {"comfy_ok": True, "models": {}, "rows": [], "hardware": "WeVisOne-VL"}
        remote = SimpleNamespace(settings=Settings(remote_fibo=True))
        self.assertEqual(self.refresher(remote).select_look(remote), before)
        helper = SimpleNamespace(settings=Settings(remote_fibo=False), selection_helper=True)
        self.assertEqual(self.refresher(helper).select_look(helper), before)
        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        r = self.refresher(app)
        other = SimpleNamespace(settings=Settings(remote_fibo=False))
        r.service = SimpleNamespace(app=app, app_for=lambda _mode: other)
        self.assertEqual(r.select_look(other), before)
        r = self.refresher(app)
        r.look.side_effect = RuntimeError("no")
        self.assertEqual(r.select_look(app), before)
        r.look.side_effect = None
        r.look.return_value = {"comfy_ok": False}
        self.assertEqual(r.select_look(app), before)

    def test_the_loop_keeps_them_for_select_and_never_caches_them(self):
        import threading

        app = SimpleNamespace(settings=Settings(remote_fibo=False))
        r = self.refresher(app)
        r.mode, r.lock, r.facts, r.inventories = "select", threading.Lock(), {}, {}
        r._look_around = Mock(return_value=True)
        r._save_cache = Mock()
        r.wake = Mock()
        r.wake.wait.side_effect = Stop
        with patch("openfill_photocraft.comfy_connection.on_attempt_end"), self.assertRaises(Stop):
            r._loop()
        self.assertEqual([row["id"] for row in r.inventories["select", ""]["rows"]], [INT8, BF16])
        r._save_cache.assert_not_called()


# Manage models in Select, and the setup card -------------------------------------------------------------------------


@unittest.skipIf(tk is None, "Tk not installed")
class CardTests(unittest.TestCase):
    def setUp(self):
        from openfill_photocraft import canvas_engine as ce

        self.ce = ce
        aware = patch.object(scale, "screen_aware", return_value=False)
        aware.start()
        self.addCleanup(aware.stop)
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Tk needs a display") from exc
        self.root.withdraw()
        self.addCleanup(self.dispose)
        self.errors = []
        self.root.report_callback_exception = lambda _type, value, tb: self.errors.append(value)
        self.facts = {"comfy_ok": True, "rows": [*rows(), select_row(INT8), select_row(BF16)]}
        self.bar = bar = select_bar(self.facts)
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

    def buttons(self, text):
        return [w for w in children(self.card.body) if isinstance(w, tk.Button) and w.cget("text").strip() == text]

    def select_mode(self):
        self.card.ws.mode = "select"
        self.bar.tab.get.return_value = "select"
        self.facts["rows"] = [select_row(INT8), select_row(BF16)]  # Refresher.select_look: Select's own rows

    def test_manage_models_in_select_offers_its_model(self):
        self.select_mode()
        refresh = self.ce._local_models(self.card, self.card.body)
        refresh()
        texts = self.texts()
        self.assertIn(names.CATALOG[INT8], texts)
        self.assertIn(names.CATALOG[BF16], texts)
        self.assertNotIn("Switch to Generate, Edit or Remove to manage its models.", texts)
        downloads = self.buttons("Download")
        self.assertEqual(len(downloads), 2)
        with patch.object(self.ce.threading, "Thread", Now):
            downloads[0].invoke()
        self.service.app.queue_download.assert_called_once()
        self.assertIn(self.service.app.queue_download.call_args.args[0], (INT8, BF16))

    def test_an_installed_select_model_can_be_removed(self):
        self.select_mode()
        self.facts["rows"] = [select_row(INT8, installed=True), select_row(BF16)]
        refresh = self.ce._local_models(self.card, self.card.body)
        refresh()
        self.assertIn(names.CATALOG[INT8], self.texts())
        self.assertNotIn(names.CATALOG[BF16], self.texts())  # Installed is shown first when one is there
        trash = [w for w in children(self.card.body)
                 if isinstance(w, tk.Button) and not w.cget("text").strip() and w.cget("image")]
        self.assertTrue(trash)

    def test_select_on_another_computer_says_where(self):
        self.select_mode()
        self.facts["rows"] = []
        self.service.app_for.return_value = Mock()
        refresh = self.ce._local_models(self.card, self.card.body)
        refresh()
        self.assertIn(self.ce.SELECT_ELSEWHERE, self.texts())

    def test_other_tools_keep_helper_files_out_of_available(self):
        listed = self.ce._visible_rows([select_row(INT8), dict(select_row(BF16), capabilities=["patch"])],
                                       False, "All tools", "")
        self.assertEqual([r["id"] for r in listed], [INT8])
        self.assertEqual([r["id"] for r in self.ce._visible_rows([select_row(INT8)], False, "Select", "")], [INT8])
        self.assertEqual(self.ce._visible_rows([select_row(INT8)], False, "Edit", ""), [])
        with_modes = dict(select_row(INT8), supportedModes=supported_modes(["select"], remote=False))
        self.assertEqual(len(self.ce._visible_rows([with_modes], False, "Select", "")), 1)

    def test_the_setup_card_offers_it_after_the_starters_with_its_size(self):
        refresh = self.ce.local_engine(self.card)
        self.root.update_idletasks()
        self.assertLessEqual(self.card.body.winfo_reqwidth(), 425)
        self.assertLessEqual(self.card.body.winfo_reqheight(), 590)
        texts = self.texts()
        self.assertIn("Start here: two free models that suit this computer.", texts)
        self.assertIn(canvas_start.SELECT_OFFER, texts)
        self.assertIn(names.CATALOG[INT8], texts)  # the size offered says how it differs (round 4 follow-up)
        self.assertLess(texts.index("Get both (2.3 GB)"), texts.index(canvas_start.SELECT_OFFER))
        with patch.object(canvas_start.threading, "Thread", Now):
            (button,) = self.buttons("Get it (2.7 GB)")
            button.invoke()
        self.assertEqual([c.args[0] for c in self.service.app.queue_download.call_args_list], [INT8])
        self.facts["rows"] = [*rows(), select_row(INT8, status="Downloading 5%"), select_row(BF16)]
        refresh()
        self.assertIn("Downloading 5%", self.texts())

    def test_ready_then_the_select_model(self):
        self.facts["rows"] = [*rows(), select_row(INT8), select_row(BF16)]
        refresh = canvas_start.block(self.card, self.card.body)
        with patch.object(canvas_start.threading, "Thread", Now):
            self.buttons("Get both (2.3 GB)")[0].invoke()
        self.facts["rows"] = [*rows(lama_big=True, dreamshaper_8_inpainting=True), select_row(INT8), select_row(BF16)]
        refresh()
        texts = self.texts()
        self.assertIn(canvas_start.READY_LINE, texts)
        self.assertIn(canvas_start.SELECT_OFFER, texts)
        self.assertTrue(self.buttons("Get it (2.7 GB)"))
        self.facts["rows"] = [*rows(lama_big=True, dreamshaper_8_inpainting=True), select_row(INT8, installed=True),
                              select_row(BF16)]
        refresh()
        self.assertIn(canvas_start.READY_LINE, self.texts())
        self.assertNotIn(canvas_start.SELECT_OFFER, self.texts())


if __name__ == "__main__":
    unittest.main()
