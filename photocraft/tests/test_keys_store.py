# SPDX-License-Identifier: Apache-2.0
"""Roodini's one key store (roodini.key_store): Windows DPAPI with Roodini's entropy in a user-only file, the macOS
Keychain and the Linux Secret Service with their tools mocked, the one-time import of environment variables, the
Hugging Face key moved out of config.json, and no key in logs, reprs, errors or the page's JSON.

Only sentinel keys, only temporary folders; no cloud service is called."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]

from roodini_photocraft import cloud_settings as cfg  # noqa: E402

from roodini import key_store as ks  # noqa: E402
from roodini import log as core_log  # noqa: E402
from roodini.config import Paths, Settings  # noqa: E402

SENTINEL = "sentinel-key-0123456789-ZQXW"  # never a real key
OTHER = "sentinel-other-9876543210-PLMK"
HF = "hf_sentinelNotARealToken0123456789"
WINDOWS = os.name == "nt"
ENV_NAMES = [env for _, env in cfg.PROVIDERS.values()] + ["HF_TOKEN"]


def clean_environment(test, **values):
    """No provider variable of the test computer, only the sentinels given."""
    context = patch.dict(os.environ, {})
    context.start()
    test.addCleanup(context.stop)
    for name in ENV_NAMES:
        os.environ.pop(name, None)
    os.environ.update(values)


class Folder(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.core = self.root / "roodini"
        self.core.mkdir()
        clean_environment(self)

    def files_hold(self, text):
        """True when any file under the temporary folder holds ``text`` (or its hex or base64)."""
        forms = [text.encode(), text.encode().hex().encode(), base64.b64encode(text.encode())]
        return any(path.is_file() and any(form in path.read_bytes() for form in forms)
                   for path in self.root.rglob("*"))


# --------------------------------------------------------------------------------------------- Windows ---------


@unittest.skipUnless(WINDOWS, "Windows DPAPI")
class WindowsStore(Folder):
    def test_dpapi_round_trip_needs_roodini_entropy(self):
        blob = ks.dpapi(SENTINEL.encode())
        self.assertNotIn(SENTINEL.encode(), blob)
        self.assertEqual(ks.dpapi(blob, decrypt=True), SENTINEL.encode())
        with self.assertRaises(ks.KeyStoreError) as caught:
            ks.dpapi(blob, decrypt=True, entropy=None)  # another DPAPI program, reading the file
        self.assertNotIn(SENTINEL, str(caught.exception))
        with self.assertRaises(ks.KeyStoreError):
            ks.dpapi(blob, decrypt=True, entropy=b"some other program")

    def test_save_read_forget_and_the_file_holds_no_key(self):
        store = ks.KeyStore(self.core)
        self.assertEqual(store.kind, "windows")
        self.assertEqual(store.get("fal"), "")
        store.save("fal", SENTINEL)
        store.save(ks.HUGGING_FACE, HF)
        self.assertFalse(self.files_hold(SENTINEL))
        self.assertFalse(self.files_hold(HF))
        again = ks.KeyStore(self.core)  # another process reads the same file
        self.assertEqual(again.get("fal"), SENTINEL)
        self.assertEqual(again.get(ks.HUGGING_FACE), HF)
        self.assertEqual(again.describe("fal"), {"saved": True, "hint": SENTINEL[-4:]})
        again.forget("fal")
        self.assertEqual(ks.KeyStore(self.core).get("fal"), "")
        self.assertEqual(ks.KeyStore(self.core).get(ks.HUGGING_FACE), HF)
        self.assertEqual(store.get("fal"), "")  # the first store sees the change (the file changed)

    def test_key_file_is_readable_by_this_user_only(self):
        store = ks.KeyStore(self.core)
        store.save("openai", SENTINEL)
        path = self.core / ks.FILE_NAME
        sddl = ks.file_acl(path)
        sid = ks.current_user_sid()
        self.assertTrue(ks.user_only(sddl, sid), sddl)
        self.assertTrue(sddl.startswith("D:P"), sddl)  # protected: nothing inherited from the folder
        for other in ("WD", "BU", "AU", "BA", "SY", "S-1-1-0", "S-1-5-32-545"):
            self.assertNotIn(f";;;{other})", sddl)
        store.save("openai", OTHER)  # every save keeps it private
        self.assertTrue(ks.user_only(ks.file_acl(path), sid))
        self.assertFalse(ks.user_only("D:(A;;FA;;;WD)", sid))
        self.assertFalse(ks.user_only(f"D:P(A;;FA;;;{sid})(A;;FR;;;BU)", sid))

    def test_old_blobs_without_entropy_are_read_and_saved_again_with_it(self):
        old = base64.b64encode(ks.dpapi(SENTINEL.encode(), entropy=None)).decode()
        (self.core / ks.FILE_NAME).write_text(json.dumps({"version": 1, "keys": {"fal": old}}), "utf-8")
        store = ks.KeyStore(self.core)
        self.assertEqual(store.get("fal"), SENTINEL)
        blob = json.loads((self.core / ks.FILE_NAME).read_text("utf-8"))["keys"]["fal"]
        self.assertNotEqual(blob, old)
        raw = base64.b64decode(blob)
        self.assertEqual(ks.dpapi(raw, decrypt=True), SENTINEL.encode())
        with self.assertRaises(ks.KeyStoreError):
            ks.dpapi(raw, decrypt=True, entropy=None)
        self.assertTrue(ks.user_only(ks.file_acl(self.core / ks.FILE_NAME), ks.current_user_sid()))

    def test_keys_saved_by_0_50_in_cloud_services_move_to_the_store(self):
        old = base64.b64encode(ks.dpapi(SENTINEL.encode(), entropy=None)).decode()
        unreadable = base64.b64encode(b"not a DPAPI blob of this user").decode()
        data = {"enabled": True, "allow_images": False, "providers": {
            "fal": {"enabled": True, "protected": old}, "openai": {"enabled": False, "protected": unreadable},
            "magnific": {"enabled": True}}}
        (self.root / "cloud-services.json").write_text(json.dumps(data), "utf-8")
        settings = cfg.CloudSettings(self.root)
        self.assertEqual(settings.snapshot()[1], {"fal": SENTINEL})
        saved = json.loads((self.root / "cloud-services.json").read_text("utf-8"))
        self.assertNotIn("protected", saved["providers"]["fal"])
        self.assertEqual(saved["providers"]["openai"]["protected"], unreadable)  # never drop what can't be read
        self.assertEqual({k: v for k, v in saved.items() if k != "providers"}, {"enabled": True, "allow_images": False})
        self.assertEqual(saved["providers"]["magnific"], {"enabled": True})
        self.assertEqual(ks.KeyStore(self.core).get("fal"), SENTINEL)
        status = settings.status()
        self.assertTrue(status["providers"]["fal"]["configured"])
        self.assertFalse(status["providers"]["openai"]["configured"])
        self.assertNotIn(SENTINEL, json.dumps(status))
        self.assertFalse(self.files_hold(SENTINEL))
        # A second start finds nothing to move and changes nothing.
        before = (self.root / "cloud-services.json").read_bytes()
        self.assertEqual(cfg.CloudSettings(self.root).snapshot()[1], {"fal": SENTINEL})
        self.assertEqual((self.root / "cloud-services.json").read_bytes(), before)

    def test_a_damaged_key_file_is_set_aside_not_overwritten(self):
        (self.core / ks.FILE_NAME).write_text("{damaged", "utf-8")
        store = ks.KeyStore(self.core)
        self.assertEqual(store.get("fal"), "")
        self.assertTrue(list(self.core.glob(ks.FILE_NAME + ".damaged-*")))
        store.save("fal", SENTINEL)
        self.assertEqual(ks.KeyStore(self.core).get("fal"), SENTINEL)


# --------------------------------------------------------------------------------------- macOS and Linux ---------


class Recorder:
    """A stand-in for the key store tools: remembers every command line and answers like the real tool."""

    def __init__(self, tool):
        self.tool, self.calls, self.items = tool, [], {}

    def __call__(self, argv, stdin=None, timeout=20.0):
        self.calls.append((list(argv), stdin))
        return self.answer(list(argv), stdin)

    def argv_text(self):
        return " ".join(" ".join(argv) for argv, _ in self.calls)


class FakeSecurity(Recorder):
    def answer(self, argv, stdin):
        if argv[1:] == ["-i"]:
            words = stdin.split()
            assert words[0] == "add-generic-password", words
            account, service = words[words.index("-a") + 1], words[words.index("-s") + 1]
            assert "-w" not in words  # -w would need the key itself
            self.items[(service, account)] = bytes.fromhex(words[words.index("-X") + 1]).decode()
            return subprocess.CompletedProcess(argv, 0, "security> ", "")
        account, service = argv[argv.index("-a") + 1], argv[argv.index("-s") + 1]
        if argv[1] == "find-generic-password":
            if (service, account) not in self.items:
                return subprocess.CompletedProcess(argv, 44, "", "The specified item could not be found.")
            return subprocess.CompletedProcess(argv, 0, self.items[(service, account)] + "\n", "")
        if argv[1] == "delete-generic-password":
            return subprocess.CompletedProcess(argv, 0 if self.items.pop((service, account), None) else 44, "", "")
        raise AssertionError(argv)


class FakeSecretTool(Recorder):
    running = True

    def answer(self, argv, stdin):
        if not self.running:
            return subprocess.CompletedProcess(argv, 1, "", "Cannot autolaunch D-Bus without X11 $DISPLAY")
        attributes = tuple(a for a in argv[2:] if not a.startswith("--"))
        if argv[1] == "store":
            self.items[attributes] = stdin
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[1] == "lookup":
            if attributes not in self.items:
                return subprocess.CompletedProcess(argv, 1, "", "")
            return subprocess.CompletedProcess(argv, 0, self.items[attributes], "")
        if argv[1] == "clear":
            self.items.pop(attributes, None)
            return subprocess.CompletedProcess(argv, 0, "", "")
        raise AssertionError(argv)


class MacStore(Folder):
    def store(self):
        self.tool = FakeSecurity(sys.executable)  # any file that exists stands in for /usr/bin/security
        return ks.KeyStore(self.core, backend=ks.MacKeychain(tool=sys.executable, run=self.tool))

    def test_keychain_round_trip_never_puts_the_key_on_a_command_line(self):
        store = self.store()
        self.assertEqual(store.kind, "macos")
        store.save("fal", SENTINEL)
        self.assertEqual(self.tool.items[(ks.SERVICE, "fal")], SENTINEL)
        self.assertNotIn(SENTINEL, self.tool.argv_text())
        self.assertNotIn(SENTINEL.encode().hex(), self.tool.argv_text())
        stdin = [s for _, s in self.tool.calls if s]
        self.assertEqual(len(stdin), 1)
        self.assertNotIn(SENTINEL, stdin[0])  # even stdin carries it as hex only
        self.assertIn("add-generic-password -U -s Roodini -a fal -X ", stdin[0])
        fresh = ks.KeyStore(self.core, backend=ks.MacKeychain(tool=sys.executable, run=self.tool))
        self.assertEqual(fresh.get("fal"), SENTINEL)
        self.assertEqual(fresh.get("openai"), "")
        fresh.forget("fal")
        self.assertEqual(ks.KeyStore(self.core, backend=ks.MacKeychain(tool=sys.executable, run=self.tool)).get("fal"),
                         "")
        self.assertNotIn(SENTINEL, self.tool.argv_text())
        self.assertFalse(self.files_hold(SENTINEL))

    def test_a_keychain_that_does_not_keep_the_key_is_an_error(self):
        store = self.store()
        self.tool.answer = lambda argv, stdin: subprocess.CompletedProcess(argv, 44 if "find" in argv[1] else 0, "", "")
        with self.assertRaises(ks.KeyStoreError) as caught:
            store.save("fal", SENTINEL)
        self.assertNotIn(SENTINEL, str(caught.exception))

    def test_no_security_tool_refuses_to_save(self):
        store = ks.KeyStore(self.core, backend=ks.MacKeychain(tool=str(self.root / "missing"), run=Mock()))
        self.assertFalse(store.can_save())
        with self.assertRaises(ks.KeyStoreError):
            store.save("fal", SENTINEL)
        self.assertFalse(self.files_hold(SENTINEL))


class LinuxStore(Folder):
    def store(self, tool="/usr/bin/secret-tool"):
        self.tool = FakeSecretTool(tool)
        return ks.KeyStore(self.core, backend=ks.SecretService(tool=tool, run=self.tool))

    def test_secret_service_round_trip_with_the_key_on_stdin_only(self):
        store = self.store()
        self.assertEqual(store.kind, "linux")
        store.save("runware", SENTINEL)
        self.assertNotIn(SENTINEL, self.tool.argv_text())
        store_calls = [(argv, stdin) for argv, stdin in self.tool.calls if argv[1] == "store"]
        self.assertEqual(store_calls[0][0][2:], ["--label=Roodini runware", "service", "Roodini", "account", "runware"])
        self.assertEqual(store_calls[0][1], SENTINEL)
        fresh = ks.KeyStore(self.core, backend=ks.SecretService(tool="/usr/bin/secret-tool", run=self.tool))
        self.assertEqual(fresh.get("runware"), SENTINEL)
        fresh.forget("runware")
        self.assertEqual(fresh.get("runware"), "")
        self.assertFalse(self.files_hold(SENTINEL))

    def test_without_a_secret_store_nothing_is_saved_and_it_says_why(self):
        store = ks.KeyStore(self.core, backend=ks.SecretService(tool="", run=Mock()))
        self.assertEqual(store.kind, "none")
        self.assertFalse(store.can_save())
        self.assertIn("never saved in plain text", store.problem())
        self.assertEqual(store.storage(), ks.NO_STORE)
        with self.assertRaises(ks.KeyStoreError) as caught:
            store.save("fal", SENTINEL)
        self.assertIn("no secret store was found", str(caught.exception))
        self.assertEqual(store.get("fal"), "")
        self.assertEqual(list(self.core.iterdir()), [])  # not a byte written
        self.assertFalse(self.files_hold(SENTINEL))

    def test_a_keyring_that_is_not_running_refuses_without_the_key_in_the_message(self):
        store = self.store()
        self.tool.running = False
        with self.assertRaises(ks.KeyStoreError) as caught:
            store.save("fal", SENTINEL)
        self.assertNotIn(SENTINEL, str(caught.exception))
        self.assertIn("keyring", str(caught.exception))
        self.assertFalse(self.files_hold(SENTINEL))

    def test_cloud_settings_on_linux_without_a_store(self):
        backend = ks.SecretService(tool="", run=Mock())
        with patch.object(ks, "default_backend", return_value=backend):
            settings = cfg.CloudSettings(self.root)
            status = settings.status()
            self.assertFalse(status["can_save"])
            self.assertEqual(status["storage"], ks.NO_STORE)
            with self.assertRaises(ks.KeyStoreError):
                settings.configure({"providers": {"fal": {"key": SENTINEL}}})
        self.assertFalse(self.files_hold(SENTINEL))


# ----------------------------------------------------------------------------------- one-time import ---------


class MemoryBackend:
    """A key store backend in memory, for the parts that do not depend on the operating system."""

    kind = "memory"

    def __init__(self, problem=""):
        self.items, self._problem, self.writes = {}, problem, 0

    def problem(self):
        return self._problem

    def stamp(self):
        return None

    def read(self, name):
        return self.items.get(name, "")

    def write(self, name, value):
        if self._problem:
            raise ks.KeyStoreError(self._problem)
        self.writes += 1
        self.items[name] = value

    def delete(self, name):
        self.items.pop(name, None)


ks.STORAGE.setdefault("memory", "Keys are kept in memory (tests).")


class EnvironmentImport(Folder):
    def settings(self, backend):
        with patch.object(ks, "default_backend", return_value=backend):
            ks._shared.clear()
            settings = cfg.CloudSettings(self.root)
        self.addCleanup(ks._shared.clear)
        return settings

    def test_imported_once_then_environment_variables_are_ignored(self):
        backend = MemoryBackend()
        os.environ.update(FAL_KEY=SENTINEL, OPENAI_API_KEY="  " + OTHER + "  ")
        settings = self.settings(backend)
        self.assertEqual(backend.items, {"fal": SENTINEL, "openai": OTHER})
        status = settings.status()
        self.assertEqual(status["notice"], "Roodini saved your FAL_KEY and OPENAI_API_KEY in its own key store. "
                                           "You can remove the environment variables.")
        self.assertTrue(status["providers"]["fal"]["configured"])
        self.assertNotIn(SENTINEL, json.dumps(status))
        os.environ.pop("OPENAI_API_KEY")
        self.assertEqual(settings.status()["notice"], "Roodini saved your FAL_KEY in its own key store. "
                                                      "You can remove the environment variable.")
        # Later starts: a changed, a forgotten or a newly set variable is never read again.
        settings.configure({"providers": {"fal": {"clear": True}}})
        os.environ.update(FAL_KEY=OTHER, RUNWARE_API_KEY=SENTINEL, MAGNIFIC_API_KEY=SENTINEL)
        writes = backend.writes
        again = self.settings(backend)
        self.assertEqual(backend.writes, writes)
        self.assertEqual(backend.items, {"openai": OTHER})
        self.assertFalse(again.status()["providers"]["fal"]["configured"])
        self.assertFalse(again.status()["providers"]["runware"]["configured"])
        again.configure({"enabled": True, "providers": {"magnific": {"enabled": True}, "runware": {"enabled": True}}})
        self.assertEqual(again.snapshot()[1], {})  # environment keys never reach a job
        os.environ.pop("FAL_KEY")
        os.environ.pop("RUNWARE_API_KEY")
        os.environ.pop("MAGNIFIC_API_KEY")
        self.assertEqual(again.status()["notice"], "")
        marker = json.loads((self.core / ks.IMPORT_FILE).read_text("utf-8"))
        self.assertEqual(marker["saved"], ["FAL_KEY", "OPENAI_API_KEY"])
        self.assertEqual(set(marker["handled"]), {env for _, env in cfg.PROVIDERS.values()})
        self.assertNotIn(SENTINEL, (self.core / ks.IMPORT_FILE).read_text("utf-8"))

    def test_a_saved_key_wins_over_the_environment(self):
        backend = MemoryBackend()
        backend.items["fal"] = OTHER
        os.environ["FAL_KEY"] = SENTINEL
        self.settings(backend)
        self.assertEqual(backend.items, {"fal": OTHER})
        self.assertEqual(ks.import_notice(self.core), "")

    def test_without_a_store_the_import_waits_and_says_so(self):
        os.environ["FAL_KEY"] = SENTINEL
        none = MemoryBackend(problem=ks.NO_STORE)
        status = self.settings(none).status()
        self.assertEqual(none.items, {})
        self.assertTrue(status["notice"].startswith("Roodini could not save your FAL_KEY in a key store."))
        self.assertNotIn(SENTINEL, json.dumps(status))
        self.assertFalse(self.files_hold(SENTINEL))
        later = MemoryBackend()  # a keyring was installed: the next start saves it
        self.assertTrue(self.settings(later).status()["providers"]["fal"]["configured"])
        self.assertEqual(later.items, {"fal": SENTINEL})

    def test_hf_token_variable_is_not_imported(self):
        os.environ["HF_TOKEN"] = HF  # 0.50 never read it, so there is nothing to carry over
        backend = MemoryBackend()
        self.settings(backend)
        self.assertNotIn(ks.HUGGING_FACE, backend.items)


# ------------------------------------------------------------------------------- Hugging Face key move ---------


class HuggingFaceMove(Folder):
    TEXT = ('\ufeff{\r\n  "backend": "comfyui",\r\n  "hf_token": "' + HF + '",\r\n  "steps": 25,\r\n'
            '  "comfy_dir": "D:\\\\AI\\\\ComfyUI",\r\n  "prompt_history": "[\\"a \\\\\\"cat\\\\\\"\\"]"\r\n}\r\n')

    def setUp(self):
        super().setUp()
        self.backend = MemoryBackend()
        self.store = ks.KeyStore(self.core, backend=self.backend)
        self.config = self.core / "config.json"
        self.config.write_bytes(self.TEXT.encode("utf-8"))

    def test_moved_byte_safe(self):
        self.assertEqual(ks.move_config_token(self.core, self.store), "moved")
        self.assertEqual(self.backend.items[ks.HUGGING_FACE], HF)
        after = self.config.read_bytes()
        self.assertEqual(after, self.TEXT.replace(HF, "").encode("utf-8"))  # every other byte as it was
        data = json.loads(after.decode("utf-8-sig"))
        self.assertEqual(data["hf_token"], "")
        self.assertEqual(data["comfy_dir"], "D:\\AI\\ComfyUI")
        self.assertEqual(ks.move_config_token(self.core, self.store), "")  # the second start: nothing to do
        self.assertEqual(self.config.read_bytes(), after)
        self.assertEqual(Settings.load(self.config).hf_token, "")

    def test_a_store_that_cannot_save_leaves_the_file_as_it_was(self):
        none = ks.KeyStore(self.core, backend=MemoryBackend(problem=ks.NO_STORE))
        self.assertEqual(ks.move_config_token(self.core, none), ks.NO_STORE)
        self.assertEqual(self.config.read_bytes(), self.TEXT.encode("utf-8"))
        cheat = MemoryBackend()
        cheat.read = lambda name: ""  # a store that loses what it was given
        self.assertNotEqual(ks.move_config_token(self.core, ks.KeyStore(self.core, backend=cheat)), "moved")
        self.assertEqual(self.config.read_bytes(), self.TEXT.encode("utf-8"))

    def test_an_unusual_file_keeps_its_values(self):
        # The key's name written with an escape: the byte-safe edit cannot find it, so the file is written again.
        self.config.write_text('{"hf\\u005ftoken": "' + HF + '", "steps": 30, "panel": {"a": [1]}}', "utf-8")
        self.assertEqual(ks.move_config_token(self.core, self.store), "moved")
        self.assertEqual(json.loads(self.config.read_text("utf-8")), {"hf_token": "", "steps": 30, "panel": {"a": [1]}})
        self.assertNotIn(HF, self.config.read_text("utf-8"))

    def test_the_supervisor_finds_it_in_the_store(self):
        from roodini.supervisor import Logger, TaskWorker

        with patch.object(ks, "default_backend", return_value=self.backend):
            ks._shared.clear()
            self.addCleanup(ks._shared.clear)
            log = self.core / "supervisor.log"  # its own Logger, which has no info(): 0.52.0 stopped here
            worker = TaskWorker(self.core, self.config, Logger(log, "tasks"))
            self.assertEqual(worker._token(), HF)  # moved by the supervisor itself on its first read
            self.assertNotIn(HF, log.read_text("utf-8"))
            self.assertNotIn(HF, self.config.read_text("utf-8-sig"))
            self.assertEqual(worker._token(), HF)

    def test_old_profile_folders_are_never_changed(self):
        profile = self.root / "profile"
        old = profile / "openfill"
        old.mkdir(parents=True)
        (old / "config.json").write_bytes(self.TEXT.encode("utf-8"))
        with patch.object(ks, "default_backend", return_value=self.backend):
            ks._shared.clear()
            self.addCleanup(ks._shared.clear)
            base = Paths.for_profile(profile).base
            self.assertEqual(base, profile / "roodini")
            self.assertIn("moved", ks.first_start(base))
        self.assertEqual((old / "config.json").read_bytes(), self.TEXT.encode("utf-8"))
        self.assertEqual(json.loads((base / "config.json").read_text("utf-8-sig"))["hf_token"], "")
        self.assertEqual(self.backend.items[ks.HUGGING_FACE], HF)

    @unittest.skipUnless(WINDOWS, "Windows DPAPI")
    def test_real_store_on_windows(self):
        store = ks.KeyStore(self.core)
        self.assertEqual(ks.move_config_token(self.core, store), "moved")
        self.assertEqual(ks.KeyStore(self.core).get(ks.HUGGING_FACE), HF)
        self.assertFalse(self.files_hold(HF))

    def test_app_save_and_forget_use_the_store(self):
        from roodini.app import App
        from roodini.backend import BackendError

        app = object.__new__(App)
        app.paths = SimpleNamespace(base=self.core)
        app.keys = self.store
        app.save_token("  " + SENTINEL + " ")
        self.assertEqual(self.backend.items[ks.HUGGING_FACE], SENTINEL)
        self.assertEqual(app.hf_key_status(), {"saved": True, "hint": SENTINEL[-4:], "can_save": True, "problem": ""})
        with self.assertRaises(BackendError):
            app.save_token("   ")
        app.forget_token()
        self.assertFalse(app.hf_key_status()["saved"])
        self.assertNotIn(SENTINEL, self.config.read_text("utf-8-sig"))


# ------------------------------------------------------------------------------------- never shown ---------


class NeverShown(Folder):
    def test_logs_redact_every_key_the_store_knows(self):
        backend = MemoryBackend()
        store = ks.KeyStore(self.core, backend=backend)
        store.save("fal", SENTINEL)
        path = self.root / "roodini.log"
        logger = core_log.get_logger(path, name="test-keys-log")
        self.addCleanup(lambda: [h.close() for h in logger.handlers])
        logger.info("a reply quoted %s back", SENTINEL)
        logger.warning("headers: Authorization: Key %s, x-api-key: %s, ?api_key=%s", OTHER, OTHER, OTHER)
        logger.error("in a traceback: ValueError('%s')", SENTINEL)
        for handler in logger.handlers:
            handler.flush()
        text = path.read_text("utf-8")
        self.assertNotIn(SENTINEL, text)
        self.assertNotIn(OTHER, text)
        self.assertIn("[redacted]", text)

    def test_repr_and_errors_hold_no_key(self):
        backend = MemoryBackend()
        store = ks.KeyStore(self.core, backend=backend)
        store.save("fal", SENTINEL)
        self.assertNotIn(SENTINEL, repr(store))
        self.assertNotIn(SENTINEL, repr(backend.__dict__.keys()))
        settings = Settings()
        settings.hf_token = HF
        self.assertNotIn(HF, repr(settings))
        for bad in (SENTINEL + " with a space", SENTINEL + "\tx", "x" * 5000):
            with self.assertRaises(ks.KeyStoreError) as caught:
                store.save("fal", bad)
            self.assertNotIn(SENTINEL, str(caught.exception))
        with self.assertRaises(ks.KeyStoreError) as caught:
            store.save("Not A Name", SENTINEL)
        self.assertNotIn(SENTINEL, str(caught.exception))
        failing = MemoryBackend(problem="")
        failing.write = Mock(side_effect=ks.KeyStoreError("Your system keyring did not accept the key."))
        with self.assertRaises(ks.KeyStoreError) as caught:
            ks.KeyStore(self.core, backend=failing).save("fal", SENTINEL)
        self.assertNotIn(SENTINEL, str(caught.exception))
        self.assertNotIn(SENTINEL, repr(caught.exception.__context__))

    def test_page_json_holds_no_key(self):
        from roodini_photocraft import web

        backend = MemoryBackend()
        with patch.object(ks, "default_backend", return_value=backend):
            ks._shared.clear()
            self.addCleanup(ks._shared.clear)
            cloud = cfg.CloudSettings(self.root)
            cloud.configure({"enabled": True, "providers": {"fal": {"enabled": True, "key": SENTINEL}}})
        store = ks.KeyStore(self.core, backend=backend)
        store.save(ks.HUGGING_FACE, HF)
        app = SimpleNamespace(hf_key_status=lambda: dict(store.describe(ks.HUGGING_FACE), can_save=True, problem=""),
                              save_token=lambda token: store.save(ks.HUGGING_FACE, token),
                              forget_token=lambda: store.forget(ks.HUGGING_FACE))
        service = SimpleNamespace(app=app, cloud_status=cloud.status, configure_cloud=cloud.configure)
        api = web.Api(service)
        pages = [api.cloud(), api.cloud({"providers": {"openai": {"key": OTHER}}}), api.token_status(),
                 api.post("/api/models/token", {"token": HF})]
        text = json.dumps(pages)
        for secret in (SENTINEL, OTHER, HF):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret[:-4], text)
        self.assertEqual(pages[0]["providers"]["fal"]["hint"], SENTINEL[-4:])
        self.assertEqual(pages[2], {"ok": True, "saved": True, "hint": HF[-4:], "can_save": True, "problem": ""})
        self.assertEqual(api.post("/api/models/token", {"forget": True})["saved"], False)
        self.assertNotIn(SENTINEL, (self.root / "cloud-services.json").read_text("utf-8"))
        self.assertFalse(self.files_hold(SENTINEL))

    def test_page_shows_four_characters_at_most(self):
        from roodini_photocraft import web

        self.assertEqual(web._hint4(SENTINEL), SENTINEL[-4:])
        self.assertEqual(web._hint4("abc"), "")
        self.assertEqual(ks.KeyStore(self.core, backend=MemoryBackend()).describe("fal"), {"saved": False, "hint": ""})
        short = MemoryBackend()
        short.items["fal"] = "short-key"
        self.assertEqual(ks.KeyStore(self.core, backend=short).describe("fal"), {"saved": True, "hint": ""})

    def test_settings_text_mentions_no_environment_variable(self):
        src = ROOT / "roodini_photocraft"
        for name in ("cloud_view.py", "canvas_engine.py", "static/index.html", "web.py"):
            text = (src / name).read_text("utf-8")
            self.assertNotIn("environment variable", text.lower(), name)
            self.assertNotIn('"Environment', text, name)
            self.assertNotIn("Environment key", text, name)


if __name__ == "__main__":
    unittest.main()
