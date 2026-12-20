# SPDX-License-Identifier: Apache-2.0
"""The Hugging Face key on the GIMP side (roodini.key_store): the Models tab saves it in the key store and never in
config.json, a key the GIMP profile kept in plain text moves into the store on the first start (byte-safe, the old
OpenFill folder untouched), GIMP on macOS and Linux uses the Keychain and the Secret Service, without a store saving
is refused with a reason, and the key never goes on a command line, into a task file or a log. The headless tools
(install.ps1 -Model, tests/check_catalog_urls.py) read the saved key and no environment variable.

Only sentinel keys, only temporary folders; no GIMP, no network."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from roodini import key_store as ks
from roodini import ui_text
from roodini.app import App
from roodini.backend import BackendError
from roodini.config import Paths, Settings
from roodini.server import ServerManager
from tests.test_roo_gimp import _fake_gi

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "gimp-roodini" / "gimp-roodini.py"
MODELS_UI = ROOT / "gimp-roodini" / "roodini" / "models_ui.py"
HF = "hf_gimpKeySENTINELnot4real0123456789"  # never a real key
OTHER = "hf_otherSENTINELnot4real9876543210"
WINDOWS = os.name == "nt"
# An OpenFill-era GIMP config.json: a BOM, CRLF line ends, escapes, and the key in plain text.
OLD_TEXT = ('\ufeff{\r\n  "backend": "comfyui",\r\n  "hf_token": "' + HF + '",\r\n  "steps": 25,\r\n'
            '  "comfy_dir": "D:\\\\AI\\\\ComfyUI_windows_portable",\r\n  "active_model": "lama"\r\n}\r\n')


class MemoryBackend:
    """A key store backend in memory, for the parts that do not depend on the operating system."""

    kind = "windows"

    def __init__(self, problem=""):
        self.items, self._problem = {}, problem

    def problem(self):
        return self._problem

    def stamp(self):
        return None

    def read(self, name):
        return self.items.get(name, "")

    def write(self, name, value):
        if self._problem:
            raise ks.KeyStoreError(self._problem)
        self.items[name] = value

    def delete(self, name):
        self.items.pop(name, None)


def holds(folder: Path, text: str) -> list[str]:
    """The files under ``folder`` that hold ``text`` (plain, hex or base64)."""
    import base64

    forms = [text.encode(), text.encode().hex().encode(), base64.b64encode(text.encode())]
    return [p.name for p in folder.rglob("*") if p.is_file() and any(f in p.read_bytes() for f in forms)]


class Profile(unittest.TestCase):
    """A GIMP profile as OpenFill left it (<profile>/openfill/config.json with the key in plain text)."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini keys ")))
        self.profile = self.tmp / "GIMP" / "3.2"
        self.old = self.profile / "openfill" / "config.json"
        self.old.parent.mkdir(parents=True)
        self.old.write_bytes(OLD_TEXT.encode("utf-8"))
        clean = {k: v for k, v in os.environ.items() if k not in ("HF_TOKEN", "GIMP3_DIRECTORY")}
        self.enterContext(mock.patch.dict(os.environ, clean, clear=True))
        ks._shared.clear()
        self.addCleanup(ks._shared.clear)

    def memory(self, problem=""):
        backend = MemoryBackend(problem)
        self.enterContext(mock.patch.object(ks, "default_backend", return_value=backend))
        return backend

    def tearDown(self):
        self.assertEqual(self.old.read_bytes(), OLD_TEXT.encode("utf-8"), "OpenFill's settings folder changed")


class FirstStart(Profile):
    def test_the_gimp_profiles_key_moves_into_the_store_byte_safe(self):
        backend = self.memory()
        paths = Paths.for_profile(self.profile)
        self.assertEqual(paths.config.read_bytes(), OLD_TEXT.encode("utf-8"))  # the rename's copy, as before
        self.assertIn("moved", ks.first_start(paths.base))
        self.assertEqual(backend.items[ks.HUGGING_FACE], HF)
        self.assertEqual(paths.config.read_bytes(), OLD_TEXT.replace(HF, "").encode("utf-8"))
        self.assertEqual(Settings.load(paths.config).hf_token, "")
        self.assertEqual(ks.first_start(paths.base), "")  # the next start: nothing left to move
        self.assertEqual(holds(paths.base, HF), [])

    def load_entry(self):
        gi, repository, _made = _fake_gi(self.profile)
        spec = importlib.util.spec_from_file_location("gimp_roodini_keys_under_test", ENTRY)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}), \
                mock.patch.object(sys, "platform", "linux"), mock.patch.object(sys, "path", sys.path.copy()):
            spec.loader.exec_module(module)
        return module

    def drop_log_handlers(self):
        """The plug-in log's file handler, closed so the temporary profile can be removed."""
        logger = logging.getLogger("roodini")
        here = os.path.normcase(os.path.realpath(self.tmp))
        for handler in list(logger.handlers):
            name = os.path.normcase(os.path.realpath(getattr(handler, "baseFilename", "") or os.devnull))
            if name.startswith(here):
                logger.removeHandler(handler)
                handler.close()

    def test_the_plug_in_moves_it_before_a_settings_load_that_may_save(self):
        backend = self.memory()
        self.addCleanup(self.drop_log_handlers)
        module = self.load_entry()
        module._load_models_cache()  # registration, at GIMP's start: reads only, never the key store
        self.assertEqual(backend.items, {})
        self.assertIn(HF, (self.profile / "roodini" / "config.json").read_text("utf-8-sig"))
        paths = module._settings_paths()
        self.assertEqual(paths.base, self.profile / "roodini")
        self.assertEqual(backend.items[ks.HUGGING_FACE], HF)
        self.assertEqual(paths.config.read_bytes(), OLD_TEXT.replace(HF, "").encode("utf-8"))
        self.assertNotIn(HF, paths.log.read_text("utf-8"))
        self.assertIn("key store", paths.log.read_text("utf-8"))

    def test_every_settings_save_of_the_plug_in_follows_the_move(self):
        # A Settings object loaded before the move would write the key back on its save: every function of the
        # entry script that saves settings takes its paths from _settings_paths().
        tree = ast.parse(ENTRY.read_text("utf-8"))
        savers = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            calls = [c for c in ast.walk(node) if isinstance(c, ast.Call)]
            saves = [c for c in calls if isinstance(c.func, ast.Attribute) and c.func.attr == "save"]
            if saves:
                savers.append(node.name)
                names = {c.func.id for c in calls if isinstance(c.func, ast.Name)}
                self.assertIn("_settings_paths", names, node.name)
        self.assertEqual(sorted(savers), ["_generation_dialog", "run_settings"])

    def test_without_a_store_the_key_stays_and_the_reason_is_given(self):
        backend = self.memory(problem=ks.NO_STORE)
        paths = Paths.for_profile(self.profile)
        note = ks.first_start(paths.base)
        self.assertIn(ks.NO_STORE, note)
        self.assertNotIn(HF, note)
        self.assertEqual(paths.config.read_bytes(), OLD_TEXT.encode("utf-8"))  # exactly as it was
        self.assertEqual(backend.items, {})

    @unittest.skipUnless(WINDOWS, "Windows DPAPI")
    def test_real_store_on_windows(self):
        paths = Paths.for_profile(self.profile)
        self.assertIn("moved", ks.first_start(paths.base))
        self.assertEqual(ks.KeyStore(paths.base).get(ks.HUGGING_FACE), HF)
        self.assertTrue((paths.base / ks.FILE_NAME).is_file())
        self.assertTrue(ks.user_only(ks.file_acl(paths.base / ks.FILE_NAME), ks.current_user_sid()))
        self.assertEqual(holds(paths.base, HF), [])


class Stores(unittest.TestCase):
    def test_gimp_on_macos_and_linux_uses_the_keychain_and_the_secret_service(self):
        with mock.patch.object(ks, "os", SimpleNamespace(name="posix")):
            with mock.patch.object(ks, "sys", SimpleNamespace(platform="darwin")):
                self.assertIsInstance(ks.default_backend("unused"), ks.MacKeychain)
            with mock.patch.object(ks, "sys", SimpleNamespace(platform="linux")):
                self.assertIsInstance(ks.default_backend("unused"), ks.SecretService)

    def test_linux_without_secret_tool_refuses_and_says_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp)
            (core / "config.json").write_text('{"hf_token": "", "steps": 25}\n', "utf-8")
            app = object.__new__(App)
            app.paths = SimpleNamespace(base=core, config=core / "config.json")
            app.keys = ks.KeyStore(core, backend=ks.SecretService(tool=""))
            with self.assertRaises(BackendError) as caught:
                app.save_token(HF)
            self.assertEqual(str(caught.exception), ks.NO_STORE)
            status = app.hf_key_status()
            self.assertEqual(status, {"saved": False, "hint": "", "can_save": False, "problem": ks.NO_STORE})
            self.assertEqual(ui_text.hf_key_state(status), ks.NO_STORE)
            self.assertEqual(holds(core, HF), [])
            self.assertEqual(json.loads((core / "config.json").read_text("utf-8")), {"hf_token": "", "steps": 25})


class ModelsTab(unittest.TestCase):
    def setUp(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.core = tmp / "roodini"
        self.core.mkdir()
        self.config = self.core / "config.json"
        Settings(steps=31).save(self.config)
        self.backend = MemoryBackend()
        self.app = object.__new__(App)
        self.app.paths = SimpleNamespace(base=self.core, config=self.config)
        self.app.keys = ks.KeyStore(self.core, backend=self.backend)

    def test_saving_the_key_puts_it_in_the_store_never_in_config(self):
        before = self.config.read_bytes()
        self.app.save_token("  " + HF + " ")
        self.assertEqual(self.backend.items[ks.HUGGING_FACE], HF)
        self.assertEqual(self.config.read_bytes(), before)
        settings = Settings.load(self.config)  # the Settings dialog saving its General tab afterwards
        settings.steps = 33
        settings.save(self.config)
        self.assertNotIn(HF, self.config.read_text("utf-8"))
        status = self.app.hf_key_status()
        self.assertEqual(status, {"saved": True, "hint": HF[-4:], "can_save": True, "problem": ""})
        self.assertEqual(ui_text.hf_key_state(status), "Saved · ends " + HF[-4:])
        self.assertNotIn(HF, repr(status) + ui_text.hf_key_state(status))
        self.app.forget_token()
        self.assertEqual(self.backend.items, {})
        self.assertEqual(ui_text.hf_key_state(self.app.hf_key_status()), "Not saved")

    def test_an_empty_box_is_refused_and_keeps_the_saved_key(self):
        self.app.save_token(HF)
        with self.assertRaises(BackendError) as caught:
            self.app.save_token("   ")
        self.assertIn("Paste", str(caught.exception))
        self.assertEqual(self.backend.items[ks.HUGGING_FACE], HF)

    def test_the_models_tab_never_reads_or_shows_a_saved_key(self):
        text = MODELS_UI.read_text("utf-8")
        self.assertNotIn("hf_token", text)
        tree = ast.parse(text)
        boxes = 0
        for call in ast.walk(tree):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "set_text"
                    and isinstance(call.func.value, ast.Attribute) and call.func.value.attr == "token"):
                boxes += 1
                self.assertEqual([a.value for a in call.args if isinstance(a, ast.Constant)], [""])
        self.assertGreaterEqual(boxes, 2)  # emptied when shown and after Save
        for name in ("app.save_token", "app.forget_token", "app.hf_key_status", "set_visibility(False)"):
            self.assertIn(name, text)


class NeverOnACommandLine(unittest.TestCase):
    def test_the_supervisor_and_its_tasks_get_names_and_paths_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "roodini"
            base.mkdir()
            backend = MemoryBackend()
            ks.KeyStore(base, backend=backend).save(ks.HUGGING_FACE, HF)
            server = ServerManager(Settings(), Paths(base))
            spawned = []
            with mock.patch.object(server, "_spawn_detached", spawned.append), \
                    mock.patch.object(server, "_helper_python", return_value="python"), \
                    mock.patch.object(server, "task_worker_alive", return_value=False):
                server.queue_task({"type": "download", "model_id": "flux1-fill-dev", "use_token": True})
            self.assertTrue(spawned)
            self.assertIn("--config", spawned[0])
            self.assertNotIn(HF, " ".join(spawned[0]))
            self.assertEqual(holds(base, HF), [])

    def test_the_headless_tools_read_no_key_from_the_environment_or_the_command_line(self):
        install = (ROOT / "install.ps1").read_text("utf-8")
        self.assertNotIn("$env:HF_TOKEN", install)
        self.assertNotIn("[string]$HfToken", install)
        self.assertIn('-H "@-"', install)  # the key goes to curl on stdin
        check = (ROOT / "tests" / "check_catalog_urls.py").read_text("utf-8")
        self.assertNotIn("os.environ", check)
        self.assertNotIn('"--token"', check)

    def test_check_catalog_urls_sends_the_saved_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            core = Path(tmp) / "roodini"
            core.mkdir()
            backend = MemoryBackend()
            backend.items[ks.HUGGING_FACE] = HF
            spec = importlib.util.spec_from_file_location("check_urls_under_test", ROOT / "tests" / "check_catalog_urls.py")
            module = importlib.util.module_from_spec(spec)
            with mock.patch.object(sys, "path", sys.path.copy()):
                spec.loader.exec_module(module)
            sent, out = [], io.StringIO()
            for argv, want in (([], None), (["--keys-from", str(core)], HF)):
                sent.clear()
                with mock.patch.object(module, "head", lambda url, token=None: (sent.append(token), (200, None))[1]), \
                        mock.patch.object(ks, "default_backend", return_value=backend), \
                        mock.patch.dict(os.environ, {"HF_TOKEN": OTHER}), \
                        mock.patch.object(sys, "argv", ["check", *argv]), \
                        contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
                    module.main()
                self.assertTrue(sent)
                self.assertEqual(set(sent), {want})
            self.assertNotIn(HF, out.getvalue())


def _powershell() -> str | None:
    return shutil.which("powershell") if WINDOWS else None


@unittest.skipIf(_powershell() is None, "install.ps1 is the Windows installer")
class InstallPs1Key(unittest.TestCase):
    """install.ps1 -Model reads the key saved in Settings > Models from the key store: its functions, run alone."""

    FUNCTIONS = ("Get-ProfileDirs", "Read-JsonQuiet", "Get-SavedHfKey")

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.profile = self.tmp / "GIMP" / "3.2"
        self.core = self.profile / "roodini"
        self.core.mkdir(parents=True)

    def read_key(self, environ=None):
        text = (ROOT / "install.ps1").read_text("utf-8")
        parts = []
        for name in self.FUNCTIONS:
            found = re.search(r"(?ms)^function " + re.escape(name) + r"\b.*?^}\n", text)
            self.assertIsNotNone(found, name)
            parts.append(found.group(0))
        quoted = str(self.profile).replace("'", "''")
        script = self.tmp / "read-key.ps1"
        script.write_text("$ErrorActionPreference = 'Stop'\n$ProfileDir = '" + quoted + "'\n" + "".join(parts)
                          + "$want = [Console]::In.ReadLine()\n$got = Get-SavedHfKey\n"
                          + "if (-not $got) { 'empty' } elseif ($got -ceq $want) { 'same' } else { 'differ' }\n",
                          encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("HF_TOKEN", "GIMP3_DIRECTORY")}
        env.update(environ or {})
        done = subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                               str(script)], input=HF + "\n", capture_output=True, text=True, env=env, timeout=120)
        self.assertNotIn(HF, done.stdout + done.stderr)
        return done.stdout.strip()

    def test_the_saved_key_is_read(self):
        ks.KeyStore(self.core).save(ks.HUGGING_FACE, HF)
        self.assertEqual(self.read_key(), "same")

    def test_a_blob_without_the_entropy_is_read_too(self):
        import base64

        blob = base64.b64encode(ks.dpapi(HF.encode("ascii"), entropy=None)).decode("ascii")
        (self.core / ks.FILE_NAME).write_text(json.dumps({"version": 1, "keys": {ks.HUGGING_FACE: blob}}), "utf-8")
        self.assertEqual(self.read_key(), "same")

    def test_no_saved_key_and_the_environment_is_ignored(self):
        self.assertEqual(self.read_key({"HF_TOKEN": HF}), "empty")


if __name__ == "__main__":
    unittest.main()
