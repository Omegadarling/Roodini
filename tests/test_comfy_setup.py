# SPDX-License-Identifier: Apache-2.0
"""ComfyUI setup logic: manifest, detection, pre-flight, and the setup as GIMP's Roodini runs it (network and programs played;
the five steps themselves are in test_engine_setup.py)."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import catalog, comfy_setup, downloads, engine_folder, hardware
from roodini.comfy_setup import SetupError, StepError
from roodini.config import ENGINE_FOLDER, engine_state
from roodini.hardware import Hardware
from tests import engine_logs
from tests.engine_stage import INPAINT, NEW, WHEEL, Stage, files_below, says, write

GB = 1024**3
ROOT = Path(__file__).resolve().parent.parent
RAW = json.loads((ROOT / "models" / "comfy_setup.json").read_text(encoding="utf-8"))


def make_portable(path: Path) -> Path:
    (path / "python_embeded").mkdir(parents=True)
    (path / "python_embeded" / "python.exe").write_bytes(b"")
    (path / "ComfyUI" / "custom_nodes").mkdir(parents=True)
    (path / "ComfyUI" / "main.py").write_text("")
    return path


def make_checkout(path: Path) -> Path:
    write(path / ".venv" / "Scripts" / "python.exe")
    write(path / "main.py")
    return path


class ManifestTests(unittest.TestCase):
    def test_shipped_manifest_parses(self):
        m = comfy_setup.load_manifest(ROOT / "models" / "comfy_setup.json")
        self.assertTrue(m.archive_url.endswith(m.archive_name))
        self.assertIn(m.version, m.archive_url)
        self.assertEqual(len(m.archive_sha256), 64)
        self.assertGreater(m.archive_size, 1_000_000_000)

    def test_nodes_are_the_catalog_pins(self):
        m = comfy_setup.load_manifest(ROOT / "models" / "comfy_setup.json")
        pins = {(n.repo, n.folder, n.commit) for e in catalog.load_catalog() for n in e.requires_nodes}
        for n in m.nodes:
            if n.folder == "comfyui-inpaint-nodes":
                self.assertIn((n.repo, n.folder, n.commit), pins)

    def _with(self, **changes):
        raw = json.loads(json.dumps(RAW))
        for path, value in changes.items():
            node = raw
            *head, last = path.split(".")
            for k in head:
                node = node[k]
            node[last] = value
        return raw

    def test_rejects_foreign_archive_host(self):
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest(self._with(**{"comfyui.asset.url": "https://evil.example/a.7z"}))

    def test_rejects_bad_hash_and_unpinned_pip(self):
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest(self._with(**{"comfyui.asset.sha256": "abc"}))
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest(self._with(pip=["opencv-python-headless"]))

    def test_rejects_unpinned_node(self):
        raw = self._with()
        raw["nodes"][0]["commit"] = "main"
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest(raw)

    def test_missing_keys_are_reported(self):
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest({"comfyui": {}})

    def test_every_build_has_its_own_archive(self):
        m = comfy_setup.parse_manifest(RAW)
        chosen = {build: m.for_build(build) for build in comfy_setup.BUILDS}
        self.assertEqual({build: one.build for build, one in chosen.items()}, {build: build for build in comfy_setup.BUILDS})
        self.assertEqual(chosen["cpu"].archive_sha256, chosen["nvidia"].archive_sha256)
        self.assertEqual(len({one.archive_sha256 for one in chosen.values()}), 4)
        self.assertEqual({one.folder for one in chosen.values()}, {ENGINE_FOLDER})

    def test_the_number_of_files_and_their_size_belong_to_the_archive(self):
        raw = self._with(**{"comfyui.files": 60000, "comfyui.amd.files": 40000, "comfyui.intel.unpacked_bytes": 5})
        m = comfy_setup.parse_manifest(raw)
        self.assertEqual([m.for_build(b).files for b in comfy_setup.BUILDS], [60000, 60000, 40000, 60000, 60000])
        usual = RAW["comfyui"]["unpacked_bytes"]
        self.assertEqual([m.for_build(b).unpacked_bytes for b in comfy_setup.BUILDS],
                         [usual, usual, RAW["comfyui"]["amd"]["unpacked_bytes"], 5, usual])

    def test_the_unpacker_and_the_wheel_are_pinned_files_of_their_makers(self):
        m = comfy_setup.parse_manifest(RAW)
        self.assertEqual((m.unpacker.name, m.unpacker.size), ("7zr.exe", 600064))
        (wheel,) = m.wheels
        package, _, version = m.pip[0].partition("==")
        self.assertTrue(wheel.name.startswith(f"{package.replace('-', '_')}-{version}-"))  # the same version as for other ComfyUIs
        for build in comfy_setup.BUILDS:
            self.assertEqual((m.for_build(build).unpacker, m.for_build(build).wheels), (m.unpacker, m.wheels))
        for part, change in (("unpacker", {"url": "https://example.com/7zr.exe"}), ("unpacker", {"sha256": "abc"}),
                             ("unpacker", {"size": 0}), ("unpacker", {"name": "../7zr.exe"}), ("unpacker", {"name": "other.exe"})):
            with self.subTest(change), self.assertRaises(SetupError):
                comfy_setup.parse_manifest(self._with(**{part: {**RAW[part], **change}}))
        for change in ({"url": "https://example.com/" + wheel.name}, {"sha256": ""}):
            with self.subTest(change), self.assertRaises(SetupError):
                comfy_setup.parse_manifest(self._with(wheels=[{**RAW["wheels"][0], **change}]))
        without = {name: part for name, part in RAW.items() if name not in ("unpacker", "wheels")}
        self.assertEqual((comfy_setup.parse_manifest(without).unpacker, comfy_setup.parse_manifest(without).wheels), (None, ()))

    def test_the_sum_over_an_add_ons_contents_may_be_open(self):
        self.assertEqual(comfy_setup.parse_manifest(RAW).nodes[0].files_sha256, RAW["nodes"][0].get("files_sha256", ""))
        raw = self._with()
        raw["nodes"][0]["files_sha256"] = "A" * 64
        self.assertEqual(comfy_setup.parse_manifest(raw).nodes[0].files_sha256, "a" * 64)
        raw["nodes"][0]["files_sha256"] = "abc"
        with self.assertRaises(SetupError):
            comfy_setup.parse_manifest(raw)

    def test_notice_size(self):
        m = comfy_setup.parse_manifest(RAW)
        self.assertTrue(comfy_setup.download_notice(m).startswith("about 1."))


class PathTests(unittest.TestCase):
    def test_default_install_dir(self):
        self.assertEqual(
            comfy_setup.default_install_dir({"LOCALAPPDATA": "C:/Users/a/AppData/Local"}),
            Path("C:/Users/a/AppData/Local/Roodini/ComfyUI"),
        )

    def test_overall_fraction_is_monotonic(self):
        steps = [
            ("downloading", 0, 10),
            ("downloading", 5, 10),
            ("downloading", 10, 10),
            ("verifying", 1, 1),
            ("unpacking", 0, 0),
            ("nodes", 0, 0),
            ("packages", 1, 1),
        ]
        values = [comfy_setup.overall_fraction(*s) for s in steps]
        self.assertEqual(values, sorted(values))
        self.assertEqual(values[0], 0.0)
        self.assertLess(values[2], values[3] + 1e-9)


class DetectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.home.mkdir()
        self.env = {
            "APPDATA": str(self.home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def found(self):
        return comfy_setup.detect_comfy(self.env, self.home, fixed_roots=(), pinokio_roots=())

    def test_nothing_found(self):
        self.assertEqual(self.found(), [])

    def test_downloads_folder_and_double_nesting(self):
        make_portable(self.home / "Downloads" / "ComfyUI_windows_portable" / "ComfyUI_windows_portable")
        found = self.found()
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].path.name, "ComfyUI_windows_portable")
        self.assertEqual(found[0].path.parent.name, "ComfyUI_windows_portable")

    def test_desktop_base_path_from_config(self):
        base = make_portable(self.home / "Elsewhere" / "ComfyUI")
        cfg = Path(self.env["APPDATA"]) / "ComfyUI" / "config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"basePath": str(base)}), encoding="utf-8")
        found = self.found()
        self.assertEqual([(c.path, c.source) for c in found], [(base, "ComfyUI Desktop")])

    def test_desktop_base_path_without_comfy_is_ignored(self):
        base = self.home / "Docs" / "ComfyUI"
        base.mkdir(parents=True)
        cfg = Path(self.env["APPDATA"]) / "ComfyUI" / "config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"basePath": str(base)}), encoding="utf-8")
        self.assertEqual(self.found(), [])

    def test_stability_matrix_default_and_moved_library(self):
        pkg = self.home / "AppData" / "Roaming" / "StabilityMatrix" / "Data" / "Packages" / "ComfyUI"
        (pkg / "venv" / "Scripts").mkdir(parents=True)
        (pkg / "venv" / "Scripts" / "python.exe").write_bytes(b"")
        (pkg / "main.py").write_text("")
        self.assertEqual([c.source for c in self.found()], ["Stability Matrix"])

    def test_stability_matrix_library_path(self):
        lib = self.home / "Lib"
        pkg = lib / "Data" / "Packages" / "ComfyUI"
        (pkg / "venv" / "Scripts").mkdir(parents=True)
        (pkg / "venv" / "Scripts" / "python.exe").write_bytes(b"")
        (pkg / "main.py").write_text("")
        cfg = Path(self.env["APPDATA"]) / "StabilityMatrix" / "library.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"LibraryPath": str(lib)}), encoding="utf-8")
        self.assertEqual([c.path for c in self.found()], [pkg])

    def test_pinokio(self):
        app = self.home / "pinokio" / "api" / "comfy.git" / "app"
        (app / "env" / "Scripts").mkdir(parents=True)
        (app / "env" / "Scripts" / "python.exe").write_bytes(b"")
        (app / "main.py").write_text("")
        self.assertEqual([(c.path, c.source) for c in self.found()], [(app, "Pinokio")])

    def test_openfill_install_is_listed_first_and_not_duplicated(self):
        # An engine OpenFill downloaded before the rename keeps working where it is, as Roodini's own.
        make_portable(Path(self.env["LOCALAPPDATA"]) / "OpenFill" / "ComfyUI" / "ComfyUI_windows_portable")
        make_portable(self.home / "Desktop" / "ComfyUI_windows_portable")
        found = self.found()
        self.assertEqual([c.source for c in found], ["installed by Roodini", "portable folder"])

    def test_checkout_in_home_folder(self):
        # The layout macOS and Linux users get from git clone + python3 -m venv venv.
        root = self.home / "ComfyUI"
        (root / "venv" / "bin").mkdir(parents=True)
        (root / "venv" / "bin" / "python3").write_bytes(b"")
        (root / "main.py").write_text("")
        self.assertEqual([(c.path, c.source) for c in self.found()], [(root, "ComfyUI folder")])

    def test_stability_matrix_on_macos(self):
        root = self.home / "Library" / "Application Support" / "StabilityMatrix" / "Packages" / "ComfyUI"
        (root / "venv" / "bin").mkdir(parents=True)
        (root / "venv" / "bin" / "python3").write_bytes(b"")
        (root / "main.py").write_text("")
        self.assertEqual([(c.path, c.source) for c in self.found()], [(root, "Stability Matrix")])

    def test_stability_matrix_on_linux(self):
        root = self.home / ".local" / "share" / "StabilityMatrix" / "Packages" / "ComfyUI"
        (root / "venv" / "bin").mkdir(parents=True)
        (root / "venv" / "bin" / "python3").write_bytes(b"")
        (root / "main.py").write_text("")
        self.assertEqual([(c.path, c.source) for c in self.found()], [(root, "Stability Matrix")])

    def test_desktop_config_on_macos_and_linux(self):
        for folder in (self.home / "Library" / "Application Support", self.home / ".config"):
            with self.subTest(folder=folder):
                base = make_portable(self.home / folder.name / "Desk")
                cfg = folder / "ComfyUI" / "config.json"
                cfg.parent.mkdir(parents=True)
                cfg.write_text(json.dumps({"basePath": str(base)}), encoding="utf-8")
                self.assertIn((base, "ComfyUI Desktop"), [(c.path, c.source) for c in self.found()])

    def test_comfy_desktops_list(self):
        """Comfy Desktop, the app of ComfyUI's makers, notes where it has put each ComfyUI."""
        mine = self.home / "my drive" / "ComfyUI 1"
        make_checkout(mine / "ComfyUI")
        cloud = {"id": "2", "installPath": ""}
        for settings in (Path(self.env["APPDATA"]) / "Comfy Desktop", self.home / "Library/Application Support/Comfy Desktop",
                         self.home / ".local/share/comfyui-desktop-2"):
            with self.subTest(settings):
                write(settings / "installations.json", json.dumps([cloud, {"id": "1", "installPath": str(mine)}, "?", None]))
                self.assertEqual([(c.path, c.source) for c in self.found()], [(mine / "ComfyUI", "Comfy Desktop")])
                for broken in ("{not json", '{"installPath": "x"}', "[]", "null", '[{"installPath": 5}]'):
                    write(settings / "installations.json", broken)
                    self.assertEqual(self.found(), [])

    def test_comfy_desktops_usual_places(self):
        for folder in (Path(self.env["LOCALAPPDATA"]) / "Comfy-Desktop" / "ComfyUI-Installs", self.home / "ComfyUI-Installs"):
            make_checkout(folder / "one" / "ComfyUI")
            write(folder / "a file.txt")
        self.assertEqual([c.source for c in self.found()], ["Comfy Desktop"] * 2)

    def test_portable_folders_with_other_names_and_in_the_cloud(self):
        """Explorer unpacks an archive into a folder named after it, and OneDrive takes over the desktop of new computers."""
        inside = ("ComfyUI_windows_portable_nvidia", ENGINE_FOLDER)
        there = [make_portable(self.home / "Downloads" / Path(*inside)), make_portable(self.home / "OneDrive/Desktop/my comfy"),
                 make_portable(self.home / "OneDrive/Documents/ComfyUI_windows_portable")]
        make_portable(self.home / "Downloads/something else")
        self.env["OneDrive"] = str(self.home / "OneDrive")
        self.assertEqual({c.path for c in self.found()}, set(there))

    def test_portable_folders_on_the_drives_of_this_computer(self):
        drives = [self.home / "drive D", self.home / "drive E", self.home / "not there"]
        there = [make_portable(drives[0] / ENGINE_FOLDER), make_portable(drives[1] / "AI" / "ComfyUI_new"),
                 make_portable(drives[1] / "Roodini" / "ComfyUI" / ENGINE_FOLDER)]
        make_portable(drives[0] / "deeper" / "down" / ENGINE_FOLDER)
        with mock.patch.object(comfy_setup, "fixed_drives", lambda: drives), mock.patch.object(comfy_setup, "FIXED_ROOTS", ()):
            found = comfy_setup.detect_comfy(self.env, self.home, pinokio_roots=())
            self.assertEqual({c.path for c in found}, set(there))
            self.assertEqual(next(c.source for c in found if c.path == there[2]), "installed by Roodini")
            self.assertEqual(self.found(), [])  # a test that names its places sees no drive
            hidden = {**self.env, "ROODINI_NO_FIXED_ROOTS": "1"}
            self.assertEqual(comfy_setup.detect_comfy(hidden, self.home), [])

    def test_a_drive_that_sleeps_is_not_waited_for(self):
        real, wake = comfy_setup._portables_in, threading.Event()
        self.addCleanup(wake.set)
        awake, sleeping = self.home / "awake", self.home / "sleeping"
        there = make_portable(awake / ENGINE_FOLDER)
        make_portable(sleeping / ENGINE_FOLDER)

        def look(folder):
            if folder.is_relative_to(sleeping):
                wake.wait(60)
            return real(folder)

        with mock.patch.object(comfy_setup, "_portables_in", look):
            self.assertEqual(comfy_setup._portables_on([sleeping, awake], wait=0.5), {awake: [there]})

    def test_only_drives_in_this_computer_are_asked(self):
        for drive in comfy_setup.fixed_drives():
            self.assertTrue(drive.exists())
        if sys.platform != "win32":
            self.assertEqual(comfy_setup.fixed_drives(), [])
            return
        kinds = {"C:\\": 3, "D:\\": 4, "E:\\": 2, "F:\\": 3}  # fixed, network, removable, fixed
        kernel = SimpleNamespace(GetLogicalDrives=lambda: 0b111100, GetDriveTypeW=kinds.get)
        with mock.patch.object(comfy_setup.ctypes, "windll", SimpleNamespace(kernel32=kernel)):
            self.assertEqual(comfy_setup.fixed_drives(), [Path("C:/"), Path("F:/")])

    def test_one_without_a_python_of_its_own(self):
        """Roodini's Python has no PyTorch. Only on Linux can the system's Python be the one that belongs to it."""
        write(self.home / "ComfyUI/main.py")
        self.assertEqual([c.path for c in self.found()], [self.home / "ComfyUI"] if sys.platform.startswith("linux") else [])

    def test_an_engine_that_is_still_being_put_in_place_is_not_offered(self):
        place = Path(self.env["LOCALAPPDATA"]) / "Roodini" / "ComfyUI"
        make_portable(place / ENGINE_FOLDER)
        self.assertEqual(len(self.found()), 1)
        comfy_setup.set_engine(place, folder=ENGINE_FOLDER, step="trying")
        self.assertEqual(self.found(), [])

    def test_broken_config_json_does_not_raise(self):
        cfg = Path(self.env["APPDATA"]) / "ComfyUI" / "config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.found(), [])


class PreflightTests(unittest.TestCase):
    m = comfy_setup.parse_manifest(RAW)

    def run_pf(self, adapters, hw=None, free=50 * GB, port_in_use=False):
        hw = hw or Hardware()
        return comfy_setup.preflight(self.m, hw, adapters, free, Path("C:/x"), 8188, port_in_use, platform="win32")

    def test_long_path_blocks_before_download(self):
        pf = comfy_setup.preflight(
            self.m,
            self.nvidia(),
            ["NVIDIA GeForce RTX 4070"],
            50 * GB,
            Path("C:/") / ("nested" * 35),
            8188,
            False,
            platform="win32",
        )
        self.assertTrue(pf.blocked)
        self.assertIn("too long", pf.text())
        self.assertIn("junction", pf.text())

    def test_macos_blocks_the_windows_download(self):
        pf = comfy_setup.preflight(self.m, Hardware(), None, 50 * GB, Path("/x"), 8188, False, platform="darwin")
        self.assertTrue(pf.blocked)
        self.assertIn("does not run on macOS", pf.text())
        self.assertIn(comfy_setup.MANUAL_INSTALL_MAC, pf.text())
        self.assertIn("I already have ComfyUI", pf.text())

    def test_linux_blocks_the_windows_download(self):
        pf = comfy_setup.preflight(self.m, Hardware(), None, 50 * GB, Path("/x"), 8188, False, platform="linux")
        self.assertTrue(pf.blocked)
        self.assertIn("does not run on Linux", pf.text())
        self.assertIn(comfy_setup.MANUAL_INSTALL_LINUX, pf.text())

    def nvidia(self, vram=8):
        return Hardware(gpu_name="NVIDIA GeForce RTX 4070", vram_bytes=vram * GB, gpu_source="nvidia-smi")

    def test_nvidia_ok(self):
        pf = self.run_pf(["NVIDIA GeForce RTX 4070"], self.nvidia())
        self.assertEqual(pf.gpu, "nvidia")
        self.assertFalse(pf.needs_cpu_choice)
        self.assertFalse(pf.blocked)
        self.assertIn("RTX 4070", pf.text())
        self.assertIn("8 GB", pf.text())

    def test_low_vram_warns(self):
        pf = self.run_pf(["NVIDIA GT 1030"], self.nvidia(2))
        self.assertEqual(pf.checks[0].level, "warn")
        self.assertIn("2 GB", pf.checks[0].message)

    def amd(self, name="AMD Radeon RX 7900 XT", vram=20):
        return Hardware(gpu_name=name, vram_bytes=vram * GB if vram else None, gpu_source="dxgi", gpu_vendor="amd")

    def test_amd_rx_7000_gets_the_amd_build(self):
        pf = self.run_pf(["AMD Radeon RX 7900 XT"], self.amd())
        self.assertEqual(pf.gpu, "amd")
        self.assertTrue(pf.amd_build)
        self.assertFalse(pf.needs_cpu_choice)
        self.assertFalse(pf.blocked)
        self.assertIn("RX 7900 XT (20 GB graphics memory)", pf.text())
        self.assertIn("build for AMD cards", pf.text())
        self.assertIn("not been tested on an AMD card", pf.text())
        self.assertNotIn("very slow", pf.text())
        chosen = pf.manifest(self.m)
        self.assertEqual(chosen.archive_name, "ComfyUI_windows_portable_amd.7z")

    def test_amd_from_adapter_name_alone(self):
        pf = self.run_pf(["AMD Radeon RX 9070 XT"])  # detection found nothing, the adapter list names it
        self.assertEqual((pf.gpu, pf.gpu_name, pf.amd_build), ("amd", "AMD Radeon RX 9070 XT", True))

    def test_older_radeon_points_at_instructions_and_is_cpu_route(self):
        pf = self.run_pf(["AMD Radeon RX 6700 XT"], self.amd("AMD Radeon RX 6700 XT", 12))
        self.assertEqual(pf.gpu, "amd")
        self.assertFalse(pf.amd_build)
        self.assertTrue(pf.needs_cpu_choice)
        self.assertIn(self.m.amd_instructions, pf.text())
        self.assertIn("very slow", pf.text())
        self.assertIn("I already have ComfyUI", pf.text())
        self.assertEqual(pf.manifest(self.m).archive_name, self.m.archive_name)

    def test_radeon_that_does_not_say_which_gets_the_amd_build_with_a_warning(self):
        pf = self.run_pf(["AMD Radeon(TM) Graphics"], self.amd("AMD Radeon(TM) Graphics", 2))
        self.assertTrue(pf.amd_build)
        self.assertEqual(pf.checks[0].level, "warn")
        self.assertIn("could not tell which Radeon", pf.text())
        self.assertIn(self.m.amd_instructions, pf.text())

    def test_amd_low_memory_warns(self):
        pf = self.run_pf(["AMD Radeon RX 7600"], self.amd("AMD Radeon RX 7600", 2))
        self.assertTrue(pf.amd_build)
        self.assertEqual(pf.checks[0].level, "warn")
        self.assertIn("2 GB", pf.checks[0].message)

    def test_amd_without_a_pinned_build_is_the_cpu_route(self):
        raw = json.loads(json.dumps(RAW))
        del raw["comfyui"]["amd"]
        m = comfy_setup.parse_manifest(raw)
        pf = comfy_setup.preflight(m, self.amd(), None, 50 * GB, Path("C:/x"), 8188, False, platform="win32")
        self.assertFalse(pf.amd_build)
        self.assertTrue(pf.needs_cpu_choice)
        self.assertEqual(m.for_amd(), m)

    def test_intel_is_the_cpu_route(self):
        pf = self.run_pf(["Intel(R) Arc(TM) A770 Graphics"])
        self.assertEqual(pf.gpu, "other")
        self.assertTrue(pf.needs_cpu_choice)
        self.assertIn("Intel", pf.text())

    def test_linux_amd_points_at_rocm(self):
        pf = comfy_setup.preflight(self.m, self.amd(), None, 50 * GB, Path("/x"), 8188, False, platform="linux")
        self.assertTrue(pf.blocked)
        self.assertEqual(pf.gpu, "amd")
        self.assertIn(comfy_setup.MANUAL_INSTALL_LINUX_AMD, pf.text())
        self.assertIn("ROCm", pf.text())
        plain = comfy_setup.preflight(self.m, Hardware(), None, 50 * GB, Path("/x"), 8188, False, platform="linux")
        self.assertNotIn("ROCm", plain.text())

    def test_gpu_kind_from_vendor(self):
        self.assertEqual(comfy_setup.gpu_kind(None, False, "amd"), "amd")
        self.assertEqual(comfy_setup.gpu_kind(None, False, "intel"), "other")
        self.assertEqual(comfy_setup.gpu_kind(None, False, "none"), "none")
        self.assertEqual(comfy_setup.gpu_kind(["AMD Radeon RX 7900 XT", "NVIDIA RTX 4090"], False), "nvidia")

    def test_no_gpu_says_very_slow(self):
        pf = self.run_pf(["Microsoft Basic Display Adapter"])
        self.assertEqual(pf.gpu, "none")
        self.assertIn("very slow", pf.text())

    def test_unknown_gpu_is_not_silently_nvidia(self):
        pf = self.run_pf(None)
        self.assertEqual(pf.gpu, "unknown")
        self.assertTrue(pf.needs_cpu_choice)

    def test_nvidia_from_adapter_name_alone(self):
        self.assertEqual(comfy_setup.gpu_kind(["NVIDIA RTX A2000"], False), "nvidia")

    def test_low_disk_blocks(self):
        pf = self.run_pf(["NVIDIA X"], self.nvidia(), free=5 * GB)
        self.assertTrue(pf.blocked)
        self.assertIn("5.0 GB are free", pf.text())

    def test_unknown_disk_warns_only(self):
        pf = self.run_pf(["NVIDIA X"], self.nvidia(), free=None)
        self.assertFalse(pf.blocked)

    def test_port_in_use(self):
        pf = self.run_pf(["NVIDIA X"], self.nvidia(), port_in_use=True)
        self.assertIn("Port 8188 is already in use", pf.text())
        self.assertNotIn("Port 8188 is free", self.run_pf(["NVIDIA X"], self.nvidia(), port_in_use=True).text())

    def test_video_controller_names_parses_output(self):
        r = SimpleNamespace(returncode=0, stdout="NVIDIA A\r\n\r\nIntel B\r\n")
        import sys

        if sys.platform == "win32":
            self.assertEqual(comfy_setup.video_controller_names(lambda *a, **k: r), ["NVIDIA A", "Intel B"])
            self.assertIsNone(
                comfy_setup.video_controller_names(lambda *a, **k: SimpleNamespace(returncode=1, stdout=""))
            )


class RunSetupTests(unittest.TestCase):
    """``run_setup``: the five steps for a task of GIMP's Roodini. Its windows know the words of STATES, count bytes and show
    whole sentences. The unpackers, pip and the engine are played by the Python that runs the tests."""

    def setUp(self):
        self.stage = Stage(self)
        self.m, self.install = self.stage.manifest, self.stage.place
        self.asked, self.told, self.log = [], [], []
        card = hardware.NvidiaCard("NVIDIA GeForce RTX 4060", 8188 * 1024**2, 8.9, "591.44")
        for patch in (mock.patch.object(downloads, "patient", self.patient), mock.patch.object(comfy_setup, "TEST_AGAIN", 0.01),
                      mock.patch.object(comfy_setup, "system_tar", lambda: "tar.exe"),
                      mock.patch.object(hardware, "nvidia_card", lambda: card),
                      mock.patch.multiple(comfy_setup._Waits, QUIET=0.05, PAUSE=0.01),
                      mock.patch.multiple(comfy_setup.engine_doctor, refused_files=lambda *_a, **_k: [], missing_runtime=lambda: [],
                                          smart_app_control=lambda: 0)):
            patch.start()
            self.addCleanup(patch.stop)

    def patient(self, url, dest, size, sha256, *, progress=None, **_more):
        self.asked.append((url, size, sha256))
        self.stage.fetch(url, dest, size, sha256)
        if progress:
            progress(size or 5, size, 1.0)

    def go(self, **kw):
        return comfy_setup.run_setup(self.m, self.install, lambda *step: self.told.append(step), kw.pop("cancel", None),
                                     self.log.append, popen=kw.pop("popen", self.stage.popen), **kw)

    def fails(self, **kw):
        with self.assertRaises(SetupError) as cm:
            self.go(**kw)
        return cm.exception

    def test_full_sequence(self):
        comfy = self.go()
        self.assertEqual(comfy, self.install / "ComfyUI_windows_portable")
        self.assertEqual(self.asked[0], (self.m.archive_url, self.m.archive_size, self.m.archive_sha256))
        states = [state for state, _done, _total in self.told]
        self.assertEqual(states[0], "downloading")
        self.assertEqual([s for i, s in enumerate(states) if s not in states[:i]], list(comfy_setup.STATES))
        tar = next(cmd for cmd in self.stage.started if "-xvf" in cmd)
        self.assertEqual(tar[0], "tar.exe")
        self.assertEqual(downloads.node_marker_commit(comfy / "ComfyUI" / "custom_nodes" / INPAINT), self.m.nodes[0].commit)
        pip = next(cmd for cmd in self.stage.started if "pip" in cmd)
        self.assertEqual(pip[:5], [str(comfy / "python_embeded" / "python.exe"), "-s", "-m", "pip", "install"])
        self.assertTrue(pip[-1].endswith(WHEEL))
        self.assertEqual(sorted(p.name for p in self.install.iterdir()), [ENGINE_FOLDER, "roodini-engine.json"])
        said = engine_state(self.install)
        self.assertEqual((said["step"], said["driver"], said["cpu"]), ("done", "591.44", False))

    def test_its_windows_count_bytes(self):
        self.go()
        for state, done, total in self.told:
            if state in ("downloading", "unpacking"):
                self.assertEqual(total, {"downloading": self.m.archive_size, "unpacking": self.m.unpacked_bytes}[state])
                self.assertLessEqual(done, total)
        fractions = [comfy_setup.overall_fraction(*step) for step in self.told]
        self.assertEqual(fractions, sorted(fractions))
        self.assertEqual(comfy_setup.bytes_of_files(self.m, "unpacking", self.m.files // 5, self.m.files), (1000, 5000))

    def test_second_run_skips_download_and_unpack(self):
        self.go()
        self.asked.clear()
        self.stage.started.clear()
        self.go()
        self.assertEqual(self.asked, [])
        self.assertFalse(any("-xvf" in cmd or "pip" in cmd for cmd in self.stage.started))

    def test_an_unpacker_that_fails_is_reported_and_costs_no_second_download(self):
        def popen(cmd, **kw):
            if "-xvf" in cmd:
                write(self.stage.comfy / "python_embeded" / "half.dll", "half")
                cmd = ["python", "-c", "import sys; sys.exit('tar.exe: Truncated 7-Zip file body')"]
            return self.stage.popen(cmd, **kw)

        err = self.fails(popen=popen)
        self.assertEqual((err.code, str(err)), ("damaged", comfy_setup.SENTENCE + " What was downloaded is kept."))
        self.assertTrue(any("Truncated 7-Zip file body" in line for line in self.log))
        self.assertIsNone(comfy_setup.comfy_layout(self.stage.comfy))
        self.go()
        self.assertEqual(sum(url == self.m.archive_url for url, _size, _sha in self.asked), 2)  # asked for, but
        self.assertEqual([name for name, _have in self.stage.loads].count(self.m.archive_name), 1)  # loaded only once

    def test_cancel_during_unpack_kills_tar(self):
        tar = []

        def popen(cmd, **kw):
            if "-xvf" in cmd:
                tar.append(self.stage.popen(["python", "-c", "import time; time.sleep(60)"], **kw))
                return tar[0]
            return self.stage.popen(cmd, **kw)

        with self.assertRaises(downloads.DownloadError) as cm:
            self.go(popen=popen, cancel=lambda: bool(tar))
        self.assertEqual(cm.exception.code, "cancelled")
        self.assertIsNotNone(tar[0].poll())

    def test_archive_without_expected_folder(self):
        self.stage.new = {name: text for name, text in NEW.items() if not name.startswith("python_embeded")}
        self.stage.publish()
        self.m = self.stage.manifest
        self.assertEqual(self.fails().code, "damaged")

    def test_a_package_that_does_not_install_does_not_end_the_setup(self):
        self.stage.pip_works = False
        self.go()
        self.assertEqual((engine_state(self.install)["step"], engine_state(self.install)["later"]), ("done", ["opencv"]))
        self.assertTrue(any("no room for a wheel" in line for line in self.log))

    def test_without_windows_tar_the_small_unpacker_is_fetched(self):
        with mock.patch.object(comfy_setup, "system_tar", lambda: None):
            self.go()
        self.assertIn((self.m.unpacker.url, self.m.unpacker.size, self.m.unpacker.sha256), self.asked)
        self.assertEqual({name: files_below(self.stage.comfy)[name] for name in NEW if "says" not in name},
                         {name: text for name, text in NEW.items() if "says" not in name})

    def test_a_computer_without_a_card_for_it(self):
        self.go(cpu=True)
        self.assertEqual([start["argv"][-1] for start in self.stage.starts()], ["--cpu"])
        self.assertEqual((engine_state(self.install)["cpu"], engine_state(self.install)["why"]), (True, ""))

    def test_an_old_driver_is_told_and_costs_only_another_test(self):
        """Its window would say "ready", and the engine would stay on the processor also with the new driver."""
        self.stage.new["ComfyUI/says.json"] = says(card=engine_logs.OLD_DRIVER, card_code=1)
        self.stage.publish()
        self.m = self.stage.manifest
        for _press in range(2):
            err = self.fails()
            self.assertEqual((err.code, str(err)), ("driver", comfy_setup.SENTENCES["driver"]))
        write(self.stage.comfy / "ComfyUI" / "says.json", says())  # a new driver is there
        self.go()
        self.assertEqual((engine_state(self.install)["cpu"], engine_state(self.install)["why"]), (False, ""))
        self.assertEqual(sum("-xvf" in cmd for cmd in self.stage.started), 1)
        self.assertEqual([name for name, _have in self.stage.loads].count(self.m.archive_name), 1)

    def test_a_card_that_is_not_seen_is_told_once_and_then_the_processor_does_it(self):
        self.stage.new["ComfyUI/says.json"] = says(card=engine_logs.NO_CARD, card_code=1)
        self.stage.publish()
        self.m = self.stage.manifest
        with mock.patch.object(hardware, "detect", lambda: Hardware("NVIDIA GeForce RTX 4060", 8 * GB, None, gpu_vendor="nvidia")):
            err = self.fails()
            self.assertEqual((err.code, str(err)), ("nocard", comfy_setup.SENTENCES["nocard"]))
            self.go()
        self.assertEqual((engine_state(self.install)["cpu"], engine_state(self.install)["why"]), (True, "nocard"))

    def test_nobody_is_told_to_look_for_a_card_that_is_not_there(self):
        """The window said so before the download, and its task may forget to say it again."""
        self.stage.new["ComfyUI/says.json"] = says(card=engine_logs.NO_CARD, card_code=1)
        self.stage.publish()
        self.m = self.stage.manifest
        for vendor in ("intel", "none", ""):
            with mock.patch.object(hardware, "detect", lambda v=vendor: Hardware(None, None, None, gpu_vendor=v)):
                self.go()
            self.assertEqual(engine_state(self.install)["cpu"], True)

    def test_whole_sentences_and_the_next_press_puts_it_in_place_again(self):
        self.stage.new["ComfyUI/says.json"] = says(card=engine_logs.BLOCKED, card_code=1)
        self.stage.publish()
        self.m = self.stage.manifest
        err = self.fails()
        self.assertEqual((err.code, str(err)), ("sac", comfy_setup.SENTENCES["sac"]))
        self.assertTrue(any("WinError 4551" in line for line in self.log))
        self.assertIn("WinError 4551", (self.install / ".download" / "engine-test.log").read_text(encoding="utf-8"))
        for reason, unpacked in (("sac", 0), ("scanner", 1), ("sac", 0)):  # a new copy helps against the second only
            self.stage.started.clear()
            comfy_setup.set_engine(self.install, failed=reason)
            write(self.stage.comfy / "ComfyUI" / "says.json", says(card=engine_logs.BLOCKED, card_code=1))
            self.fails()
            self.assertEqual(sum("-xvf" in cmd for cmd in self.stage.started), unpacked, reason)

    def test_an_engine_that_worked_and_does_not_any_more_is_put_in_place_again_by_the_second_press(self):
        self.go()
        for name in ("says.json", "folder_paths.py"):  # something took parts of it away
            (self.stage.comfy / "ComfyUI" / name).unlink()
        self.assertEqual(self.fails().code, "scanner")
        self.assertEqual((engine_state(self.install)["step"], engine_state(self.install)["failed"]), ("done", "scanner"))
        self.go()
        self.assertEqual((engine_state(self.install)["step"], engine_state(self.install)["failed"]), ("done", ""))
        write(self.stage.comfy / "ComfyUI" / "says.json", says(card=engine_logs.CRASH, card_code=1))
        err = self.fails()  # its archive went when it had started once, so nobody says that it is still there
        self.assertEqual((err.code, str(err)), ("crash", comfy_setup.SENTENCE))

    def test_every_reason_has_a_sentence(self):
        for text in (*comfy_setup.SENTENCES.values(), comfy_setup.SENTENCE):
            self.assertRegex(text, r"^[A-Z].*\.$")
            self.assertNotRegex(text, r"WinError|\b0x|\{")
        self.assertEqual(comfy_setup.in_plain_words(StepError("crash", "0xc0000005")), comfy_setup.SENTENCE)
        self.assertEqual(comfy_setup.in_plain_words(SetupError("its own words")), "its own words")

    def test_a_trouble_that_passes_by_itself_ends_the_task_with_its_sentence(self):
        """The window cannot say what is waited for, so it says it at the end."""
        with mock.patch.object(comfy_setup.shutil, "disk_usage", lambda _p: SimpleNamespace(free=0)):
            err = self.fails()
        self.assertEqual((err.code, str(err)), ("disk", comfy_setup.SENTENCES["disk"]))
        self.go()
        self.assertEqual([name for name, _have in self.stage.loads].count(self.m.archive_name), 1)

    def test_a_network_that_wants_something_is_told_and_a_break_in_the_line_is_waited_out(self):
        for why, code in (("network", ""), ("busy", ""), ("signin", "signin"), ("blocked", "blocked"), ("disk", "disk")):
            with self.subTest(why):
                def patient(url, dest, size, sha256, *, waiting=lambda **_k: None, why=why, **more):
                    waiting(why=why, until=0.0, have=5, host="github.com", detail="words", need=0)
                    waiting(why="")
                    self.patient(url, dest, size, sha256, **more)

                with mock.patch.object(downloads, "patient", patient):
                    if code:
                        err = self.fails()
                        self.assertEqual((err.code, str(err)), (code, comfy_setup.SENTENCES[code]))
                    else:
                        self.go()
                engine_folder.delete(self.install, comfy_setup._Waits(lambda: False, None))

    def test_the_way_out_of_a_company_is_left_to_the_download(self):
        """Only a caller that brings its own way to open an address passes one on."""
        with mock.patch.object(downloads, "patient", side_effect=downloads.DownloadError("cancelled", "x")) as patient:
            for opener in (None, "mine"):
                with self.assertRaises(downloads.DownloadError):
                    self.go(opener=opener)
        self.assertEqual([call.kwargs.get("opener") for call in patient.call_args_list], [None, "mine"])
        self.assertNotIn("opener", patient.call_args_list[0].kwargs)

    def test_somebody_elses_comfyui_in_the_chosen_folder(self):
        make_portable(self.stage.comfy)
        err = self.fails()
        self.assertEqual((err.code, self.asked), ("exists", []))
        self.assertIn("I already have ComfyUI", str(err))


if __name__ == "__main__":
    unittest.main()


class SupervisorSetupTaskTests(unittest.TestCase):
    def setUp(self):
        from roodini import supervisor
        from roodini.config import Settings

        self.sup = supervisor
        self.tmp = tempfile.TemporaryDirectory()
        self.profile = Path(self.tmp.name) / "openfill"
        self.profile.mkdir()
        self.cfg = self.profile / "config.json"
        Settings(comfy_dir=r"C:\nowhere").save(self.cfg)
        self.worker = supervisor.TaskWorker(self.profile, self.cfg, supervisor.Logger(self.profile / "t.log", "t"))
        self._orig = comfy_setup.run_setup

    def tearDown(self):
        comfy_setup.run_setup = self._orig
        self.tmp.cleanup()

    def task(self, **extra):
        return {"id": "t1", "type": "setup_comfy", "install_dir": str(Path(self.tmp.name) / "ComfyUI"), **extra}

    def test_success_saves_comfy_dir_and_cpu_flag(self):
        from roodini.config import Settings

        target = Path(self.tmp.name) / "ComfyUI" / "ComfyUI_windows_portable"

        def fake(manifest, install_dir, progress, cancel, log, **_more):
            progress("downloading", 5, 10)
            return target

        comfy_setup.run_setup = fake
        self.worker._setup_comfy(self.task(cpu=True))
        s = Settings.load(self.cfg, backup=False)
        self.assertEqual(s.comfy_dir, str(target))
        self.assertIn("--cpu", s.extra_server_args)
        done = self.worker.status["history"][0]
        self.assertEqual((done["state"], done["comfy_dir"]), ("done", str(target)))

    def test_relative_install_dir_is_refused(self):
        with self.assertRaises(SetupError):
            self.worker._setup_comfy(self.task(install_dir="relative/x"))

    def test_progress_status_fields(self):
        seen = []

        def fake(manifest, install_dir, progress, cancel, log, **_more):
            progress("downloading", 5, 10)
            seen.append(dict(self.worker.status["current"]))
            return Path(self.tmp.name)

        comfy_setup.run_setup = fake
        self.worker._setup_comfy(self.task())
        self.assertEqual(seen[0]["type"], "setup_comfy")
        self.assertAlmostEqual(seen[0]["fraction"], 0.275)


@unittest.skipUnless(sys.platform == "win32", "install.ps1 is the Windows installer")
class InstallScriptDetectTests(unittest.TestCase):
    """install.ps1 -DetectComfy finds the same layouts as comfy_setup.detect_comfy."""

    def run_detect(self, home: Path) -> str:
        env = dict(os.environ)
        env.update(
            USERPROFILE=str(home),
            APPDATA=str(home / "AppData" / "Roaming"),
            LOCALAPPDATA=str(home / "AppData" / "Local"),
            OPENFILL_NO_FIXED_ROOTS="1",
        )
        r = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ROOT / "install.ps1"),
                "-DetectComfy",
            ],
            capture_output=True,
            text=True,
            env=env,
            timeout=120,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_none_then_downloads_stability_matrix_and_desktop(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertIn("No ComfyUI found", self.run_detect(home))
            make_portable(home / "Downloads" / "ComfyUI_windows_portable")
            sm = home / "AppData" / "Roaming" / "StabilityMatrix" / "Data" / "Packages" / "ComfyUI"
            (sm / "venv" / "Scripts").mkdir(parents=True)
            (sm / "venv" / "Scripts" / "python.exe").write_bytes(b"")
            (sm / "main.py").write_text("")
            desk = make_portable(home / "Elsewhere")
            cfg = home / "AppData" / "Roaming" / "ComfyUI" / "config.json"
            cfg.parent.mkdir(parents=True)
            cfg.write_text(json.dumps({"basePath": str(desk)}), encoding="utf-8")
            out = self.run_detect(home)
            self.assertIn("[portable folder]", out)
            self.assertIn("[Stability Matrix]", out)
            self.assertIn("[ComfyUI Desktop]", out)
            expected = comfy_setup.detect_comfy(
                {"APPDATA": str(home / "AppData" / "Roaming"), "LOCALAPPDATA": str(home / "AppData" / "Local")},
                home,
                fixed_roots=(),
                pinokio_roots=(),
            )
            self.assertEqual(len(out.strip().splitlines()), len(expected))


class UnpackProgressTests(unittest.TestCase):
    def test_folder_bytes_counts_nested_files_and_missing_is_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a" / "b").mkdir(parents=True)
            (root / "a" / "x.bin").write_bytes(b"12345")
            (root / "a" / "b" / "y.bin").write_bytes(b"123")
            self.assertEqual(comfy_setup.folder_bytes(root), 8)
            self.assertEqual(comfy_setup.folder_bytes(root / "nope"), 0)

    def test_unpacking_fraction_follows_bytes(self):
        lo, hi = comfy_setup.STATE_SPAN["unpacking"]
        self.assertEqual(comfy_setup.overall_fraction("unpacking", 0, 100), lo)
        self.assertAlmostEqual(comfy_setup.overall_fraction("unpacking", 50, 100), (lo + hi) / 2)
        self.assertEqual(comfy_setup.overall_fraction("unpacking", 500, 100), hi)  # never past the span

    def test_the_files_are_told_twice_a_second(self):
        told, clock = [], [0.0]
        with mock.patch.object(comfy_setup.time, "monotonic", lambda: clock[0]):
            tick = comfy_setup._twice_a_second(told.append)
            for count in range(1, 60001):  # what an unpacker names in a minute
                clock[0] += 0.001
                tick(count)
        self.assertIn(len(told), (119, 120))
        self.assertEqual(told, sorted(told))


class AmdBuildTests(unittest.TestCase):
    """Reddit asks: ComfyUI's own build for AMD cards (ROCm), pinned like the NVIDIA one."""

    m = comfy_setup.parse_manifest(RAW)

    def test_manifest_has_the_pinned_amd_build(self):
        amd = self.m.for_amd()
        self.assertEqual(amd.archive_name, "ComfyUI_windows_portable_amd.7z")
        self.assertEqual(amd.archive_size, 1688825308)
        self.assertEqual(amd.archive_sha256, "636f41a1975ad40cf226868ae06a62f7f5bb157532cc10cf3475ff54547e063e")
        self.assertTrue(amd.archive_url.endswith(f"/{self.m.version}/ComfyUI_windows_portable_amd.7z"))
        self.assertEqual(amd.folder, self.m.folder)
        self.assertEqual((amd.nodes, amd.pip), (self.m.nodes, self.m.pip))
        self.assertEqual(amd.unpacked_bytes, 6750000000)
        self.assertTrue(comfy_setup.download_notice(amd).startswith("about 1.6"))

    def test_chosen(self):
        self.assertEqual(self.m.chosen().archive_name, self.m.archive_name)
        self.assertEqual(self.m.chosen(older_gpu=True).archive_name, "ComfyUI_windows_portable_nvidia_cu126.7z")
        self.assertEqual(self.m.chosen(amd=True).archive_name, "ComfyUI_windows_portable_amd.7z")

    def test_unofficial_or_unpinned_amd_build_is_refused(self):
        for key, value in (
            ("url", "https://example.com/ComfyUI_windows_portable_amd.7z"),
            ("sha256", "abc"),
            ("size", 0),
        ):
            with self.subTest(key=key):
                bad = json.loads(json.dumps(RAW))
                bad["comfyui"]["amd"]["asset"][key] = value
                with self.assertRaises(comfy_setup.SetupError):
                    comfy_setup.parse_manifest(bad)

    def test_supervisor_task_downloads_the_amd_build_without_cpu(self):
        from roodini import supervisor
        from roodini.config import Settings

        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "openfill"
            profile.mkdir()
            cfg = profile / "config.json"
            Settings(comfy_dir=r"C:\nowhere").save(cfg)
            worker = supervisor.TaskWorker(profile, cfg, supervisor.Logger(profile / "t.log", "t"))
            used = []

            def fake(manifest, install_dir, progress, cancel, log, **_more):
                used.append(manifest.archive_name)
                return Path(tmp) / "ComfyUI" / "ComfyUI_windows_portable"

            with mock.patch.object(comfy_setup, "run_setup", fake):
                worker._setup_comfy(
                    {"id": "t1", "type": "setup_comfy", "install_dir": str(Path(tmp) / "ComfyUI"), "amd": True}
                )
            self.assertEqual(used, ["ComfyUI_windows_portable_amd.7z"])
            self.assertNotIn("--cpu", Settings.load(cfg, backup=False).extra_server_args)


class OlderGpuBuildTests(unittest.TestCase):
    """Issue #2: a GTX 10 card needs the CUDA 12.6 build; the standard one's PyTorch starts at sm_75."""

    m = comfy_setup.parse_manifest(RAW)

    def hw(self, cap, name="NVIDIA GeForce GTX 1060 with Max-Q Design"):
        return Hardware(gpu_name=name, vram_bytes=6 * GB, gpu_source="nvidia-smi", compute_capability=cap)

    def pf(self, hw):
        return comfy_setup.preflight(
            self.m, hw, ["NVIDIA GeForce"], 50 * GB, Path("C:/x"), 8188, False, platform="win32"
        )

    def test_manifest_has_the_pinned_build_for_older_cards(self):
        older = self.m.for_older_gpus()
        self.assertEqual(older.archive_name, "ComfyUI_windows_portable_nvidia_cu126.7z")
        self.assertEqual(older.archive_size, 1962803660)
        self.assertEqual(older.folder, self.m.folder)
        self.assertEqual((older.nodes, older.pip), (self.m.nodes, self.m.pip))

    def test_pascal_gets_it_and_turing_does_not(self):
        pascal = self.pf(self.hw(6.1))
        self.assertTrue(pascal.older_gpu)
        self.assertIn("older than the RTX 20 series", pascal.text())
        for cap in (7.5, 8.9, None):
            with self.subTest(cap=cap):
                self.assertFalse(self.pf(self.hw(cap, "NVIDIA GeForce RTX 4070")).older_gpu)

    def test_unofficial_url_for_older_cards_is_refused(self):
        bad = json.loads(json.dumps(RAW))
        bad["comfyui"]["older_gpus"]["asset"]["url"] = "https://example.com/ComfyUI_windows_portable_nvidia_cu126.7z"
        with self.assertRaises(comfy_setup.SetupError):
            comfy_setup.parse_manifest(bad)
