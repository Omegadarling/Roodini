# SPDX-License-Identifier: Apache-2.0
"""The rename to Roodini, GIMP side: the plug-in's names (Filters > Roodini, python-fu-roodini-*, the old ids kept
for scripts only while no OpenFill plug-in is installed beside it), the GIMP profile's settings folder
(<profile>/openfill copied to <profile>/roodini on the first start, before any default is written), and the
installers (install.ps1, install.sh) over an old-layout GIMP profile.

The registration tests run the real entry script against a stand-in for GIMP's Python modules: they check what it
asks GIMP to register, not GIMP's own procedure database. Everything happens in temporary folders: a fake home, a
fake GIMP profile; no real profile, no GIMP, no network."""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from roodini import config, legacy, registration
from roodini.config import Paths, Settings

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "gimp-roodini" / "gimp-roodini.py"
TOKEN = "hf_gimpSENTINELnot4real0123456789"  # a fake secret: it must arrive intact and never be printed
OLD_CONFIG = {"hf_token": TOKEN, "comfy_dir": "D:/AI/ComfyUI_windows_portable", "active_model": "lama",
              "prompt_history": ["a red fox"], "an_unknown_future_field": {"kept": True}}


def tree(folder: Path) -> dict:
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def old_profile(profile: Path, plugin: bool = True) -> Path:
    """A GIMP profile as OpenFill (2.0.0-beta.6) left it: its settings folder (with a token, a live session's files and
    its log) and, optionally, its plug-in folder in plug-ins/."""
    settings = profile / "openfill"
    files = {
        "config.json": json.dumps(OLD_CONFIG, indent=2) + "\n",
        "hub-selected.json": '{"models": [{"id": "live-x"}]}\n',
        "models-cache.json": '{"checkpoints": ["a.safetensors"]}\n',
        "openfill.log": "old log line\n",
        "server-state.json": '{"supervisor_pid": 1}',
        "supervisor.lock": "1",
        "tasks/1-download.json": "{}",
    }
    for rel, text in files.items():
        path = settings / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if plugin:
        old = profile / "plug-ins" / "gimp-openfill"
        (old / "openfill").mkdir(parents=True)
        (old / "openfill" / "__init__.py").write_text('__version__ = "2.0.0-beta.6"\n', encoding="utf-8")
        (old / "gimp-openfill.py").write_text(
            '#!/usr/bin/env python3\nPROC_FILL = "python-fu-openfill-generative-fill"\n'
            'MENU = "<Image>/Filters/OpenFill"\n', encoding="utf-8")
    return profile


class NamesTests(unittest.TestCase):
    def test_the_new_names_and_the_old_ids_they_stand_for(self):
        self.assertEqual(registration.MENU, "<Image>/Filters/Roodini")
        self.assertEqual(registration.PROC_FILL, "python-fu-roodini-generative-fill")
        self.assertEqual(
            registration.PROCEDURES,
            tuple(f"python-fu-roodini-{a}" for a in
                  ("generative-fill", "generative-expand", "text-to-image", "settings", "stop-backend")),
        )
        for old, new in registration.ALIASES.items():
            self.assertTrue(old.startswith("python-fu-openfill-"), old)
            self.assertEqual(old.replace("openfill", "roodini"), new)
            self.assertEqual(registration.canonical(old), new)
            self.assertTrue(registration.is_alias(old))
        self.assertEqual(registration.canonical("python-fu-roodini-settings"), "python-fu-roodini-settings")
        self.assertIsNone(registration.canonical("python-fu-something-else"))

    def test_the_old_ids_only_while_no_openfill_plug_in_is_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugins = Path(tmp) / "plug-ins"
            (plugins / "gimp-roodini").mkdir(parents=True)
            self.assertEqual(registration.procedures([plugins]),
                             [*registration.PROCEDURES, *registration.ALIASES])
            (plugins / "gimp-openfill").mkdir()
            self.assertEqual(len(registration.procedures([plugins])), 10)  # a folder without its entry: not a plug-in
            (plugins / "gimp-openfill" / "gimp-openfill.py").write_text("", encoding="utf-8")
            self.assertEqual(registration.procedures([plugins]), list(registration.PROCEDURES))
            self.assertEqual(registration.legacy_plugins([plugins]), [plugins / "gimp-openfill"])

    def test_the_folders_looked_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "plug-ins" / "gimp-roodini" / "gimp-roodini.py"
            profile = Path(tmp) / "profile"
            self.assertEqual(registration.plugin_folders(entry, profile), [Path(tmp) / "plug-ins",
                                                                           profile / "plug-ins"])
            self.assertEqual(registration.plugin_folders(entry, Path(tmp)), [Path(tmp) / "plug-ins"])  # the same

    def test_the_entry_script(self):
        raw = ENTRY.read_bytes()
        self.assertTrue(raw.startswith(b"#!/usr/bin/env python3\n"))
        self.assertNotIn(b"\r\n", raw)
        text = raw.decode("utf-8")
        self.assertNotIn('GimpUi.init("gimp-openfill")', text)
        self.assertEqual(text.count('GimpUi.init("gimp-roodini")'), 6)
        runner = (ROOT / "gimp-roodini" / "roodini" / "runner.py").read_text(encoding="utf-8")
        self.assertIn('GimpUi.init("gimp-roodini")', runner)
        self.assertNotIn('os.environ.get("OPENFILL_', text)
        self.assertNotIn('"openfill", "dry-run.json"', text)
        self.assertIn('AUTHOR = "Beckett Harriman"', text)  # upstream credit and attribution stay
        self.assertIn("Stable Boy by Torben", text)
        self.assertFalse((ROOT / "gimp-openfill").exists())
        if sys.platform != "win32":
            self.assertTrue(os.access(ENTRY, os.X_OK))


# the real entry script, with a stand-in for GIMP's modules -------------------------------------------------------


class _Recorder:
    """Anything GIMP hands out: every attribute is a callable that records its call and returns another recorder."""

    def __init__(self, log=None, name="gimp"):
        self._log = [] if log is None else log
        self._name = name

    def __getattr__(self, attr):
        if attr.startswith("__"):
            raise AttributeError(attr)
        return _Recorder(self._log, f"{self._name}.{attr}")

    def __call__(self, *args, **kwargs):
        self._log.append((self._name, args, kwargs))
        return _Recorder(self._log, self._name + "()")

    def __or__(self, other):
        return self

    __ror__ = __or__


class _Procedure:
    def __init__(self, name):
        self.name, self.menus, self.calls = name, [], []

    def add_menu_path(self, path):
        self.menus.append(path)

    def __getattr__(self, attr):
        def record(*args, **kwargs):
            self.calls.append(attr)
        return record


def _fake_gi(profile: Path):
    made = []

    class PlugIn:
        __gtype__ = "gtype"

    def new(_plugin, name, *_rest):
        made.append(_Procedure(name))
        return made[-1]

    gimp = types.SimpleNamespace(
        PlugIn=PlugIn,
        Procedure=types.SimpleNamespace(new=new),
        ImageProcedure=types.SimpleNamespace(new=new),
        directory=lambda: str(profile),
        main=lambda *a: None,
        PDBProcType=_Recorder(), ProcedureSensitivityMask=_Recorder(), RunMode=_Recorder(),
        Choice=types.SimpleNamespace(new=lambda: _Recorder()),
    )
    repository = types.SimpleNamespace(Gimp=gimp, GimpUi=_Recorder(), GLib=_Recorder(),
                                       GObject=types.SimpleNamespace(ParamFlags=types.SimpleNamespace(READWRITE=3)))
    gi = types.ModuleType("gi")
    gi.require_version = lambda *a: None
    gi.repository = repository
    return gi, repository, made


class RegistrationTests(unittest.TestCase):
    """Stub check (not GIMP's PDB): the procedures the entry script asks GIMP for, and their menu paths."""

    def load(self, profile: Path):
        gi, repository, made = _fake_gi(profile)
        spec = importlib.util.spec_from_file_location("gimp_roodini_entry_under_test", ENTRY)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}), \
                mock.patch.object(sys, "platform", "linux"), mock.patch.object(sys, "path", sys.path.copy()):
            spec.loader.exec_module(module)
        return module, made

    def test_roodini_procedures_in_the_menu_and_the_old_ids_without_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile"
            profile.mkdir()
            module, made = self.load(profile)
            plugin = module.Roodini()
            names = plugin.do_query_procedures()
            self.assertEqual(names, [*registration.PROCEDURES, *registration.ALIASES])
            for name in names:
                self.assertIsNotNone(plugin.do_create_procedure(name), name)
            by_name = {p.name: p for p in made}
            for name in registration.PROCEDURES:
                self.assertEqual(by_name[name].menus, ["<Image>/Filters/Roodini"], name)
            for name in registration.ALIASES:
                self.assertEqual(by_name[name].menus, [], name)  # one menu entry per command
            self.assertIsNone(plugin.do_create_procedure("python-fu-something-else"))

    def test_with_openfill_installed_beside_it_the_old_ids_stay_openfills(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = old_profile(Path(tmp) / "profile")
            module, _made = self.load(profile)
            self.assertEqual(module.Roodini().do_query_procedures(), list(registration.PROCEDURES))
            self.assertTrue((profile / "plug-ins" / "gimp-openfill" / "gimp-openfill.py").is_file())  # left alone

    def test_creating_the_settings_procedure_reads_the_copied_settings(self):
        # Registering Settings reads the models cache through Paths.for_profile: the first start's copy happens
        # there, and the old folder stays as it was.
        with tempfile.TemporaryDirectory() as tmp:
            profile = old_profile(Path(tmp) / "profile", plugin=False)
            before = tree(profile / "openfill")
            module, _made = self.load(profile)
            module.Roodini().do_create_procedure(registration.PROC_SETTINGS)
            self.assertEqual((profile / "roodini" / "config.json").read_bytes(),
                             (profile / "openfill" / "config.json").read_bytes())
            self.assertEqual(tree(profile / "openfill"), before)

    def test_the_test_hooks_read_the_new_names_then_the_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            module, _made = self.load(Path(tmp))
            hooks = Path(tmp) / "hooks.json"
            hooks.write_text('{"autoclose": 2}', encoding="utf-8")
            clean = {k: v for k, v in os.environ.items() if not k.startswith(("ROODINI_", "OPENFILL_"))}
            with mock.patch.dict(os.environ, {**clean, "OPENFILL_TEST_UI_FILE": str(hooks)}, clear=True):
                self.assertEqual(module._test_hooks(), {"autoclose": 2})
            with mock.patch.dict(os.environ, {**clean, "ROODINI_SETTINGS_TAB": "models",
                                              "OPENFILL_SETTINGS_TAB": "general"}, clear=True):
                self.assertEqual(module._test_hooks(), {"settings_tab": "models"})


# the GIMP profile's settings folder -------------------------------------------------------------------------------


class GimpProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini gimp ")))
        self.profile = old_profile(self.tmp / "GIMP" / "3.2")
        self.old = self.profile / "openfill"
        self.before = tree(self.old)

    def tearDown(self):
        self.assertEqual(tree(self.old), self.before, "OpenFill's settings folder changed")

    def test_first_start_copies_the_settings_byte_for_byte_and_no_session(self):
        paths = Paths.for_profile(self.profile)
        self.assertEqual(paths.base, self.profile / "roodini")
        self.assertEqual(paths.config.read_bytes(), (self.old / "config.json").read_bytes())
        self.assertEqual(Settings.load(paths.config).hf_token, TOKEN)
        self.assertEqual(paths.log.name, "roodini.log")
        copied = sorted(p.name for p in paths.base.iterdir())
        self.assertEqual(copied, [".roodini-migrated.json", "config.json", "hub-selected.json", "models-cache.json"])
        self.assertNotIn(TOKEN, legacy.note(self.profile))
        self.assertNotIn(TOKEN, (paths.base / ".roodini-migrated.json").read_text(encoding="utf-8"))

    def test_a_second_start_copies_nothing_and_newer_data_wins(self):
        paths = Paths.for_profile(self.profile)
        settings = Settings.load(paths.config)
        settings.active_model = "chosen-after-the-rename"
        settings.save(paths.config)
        (paths.base / "hub-selected.json").unlink()  # removed by the artist since
        again = Paths.for_profile(self.profile)
        self.assertEqual(Settings.load(again.config).active_model, "chosen-after-the-rename")
        self.assertEqual(Settings.load(again.config).hf_token, TOKEN)
        self.assertFalse((again.base / "hub-selected.json").exists())

    def test_a_roodini_folder_made_first_gets_only_what_it_lacks(self):
        (self.profile / "roodini").mkdir()
        (self.profile / "roodini" / "models-cache.json").write_text('{"checkpoints": ["new"]}', encoding="utf-8")
        paths = Paths.for_profile(self.profile)
        self.assertEqual(json.loads((paths.base / "models-cache.json").read_text(encoding="utf-8")),
                         {"checkpoints": ["new"]})
        self.assertEqual(paths.config.read_bytes(), (self.old / "config.json").read_bytes())

    def test_a_failed_copy_stops_before_writing_settings_and_retries_on_next_start(self):
        with mock.patch.object(legacy, "_copy_verified", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError) as error:
                Paths.for_profile(self.profile)
        self.assertNotIn(TOKEN, str(error.exception))
        self.assertEqual(tree(self.old), self.before)
        self.assertFalse((self.profile / "roodini").exists())
        retry = Paths.for_profile(self.profile)
        self.assertEqual(retry.base, self.profile / "roodini")
        self.assertEqual(Settings.load(retry.config).hf_token, TOKEN)

    def test_the_log_and_profile_names(self):
        self.assertEqual((config.CONFIG_DIRNAME, config.LOG_FILENAME), ("roodini", "roodini.log"))


# the installers ---------------------------------------------------------------------------------------------------


class Installer:
    """Run an installer against the fake profile; subclasses say how."""

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="roodini install ")))
        self.home = self.tmp / "home"
        (self.home / "AppData" / "Roaming").mkdir(parents=True)
        (self.home / "AppData" / "Local").mkdir(parents=True)
        self.profile = self.tmp / "GIMP" / "3.2"

    def check(self, *args: str) -> str:
        done = self.run_installer(*args)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return " ".join((done.stdout + done.stderr).split())  # PowerShell wraps its warnings at the console width

    def test_over_openfill_settings_are_kept_and_the_old_plug_in_moved_aside(self):
        old_profile(self.profile)
        settings_before = tree(self.profile / "openfill")
        plugin_before = tree(self.profile / "plug-ins" / "gimp-openfill")
        out = self.check()
        new = self.profile / "plug-ins" / "gimp-roodini"
        self.assertTrue((new / "gimp-roodini.py").is_file())
        self.assertTrue((new / "roodini" / "registration.py").is_file())
        self.assertTrue((new / "models" / "comfy_setup.json").is_file())
        self.assertFalse((self.profile / "plug-ins" / "gimp-openfill").exists())
        (moved,) = list((self.profile / "roodini-backups").iterdir())
        self.assertTrue(moved.name.startswith("gimp-openfill-"))
        self.assertEqual(tree(moved), plugin_before)
        self.assertFalse((self.profile / "roodini").exists())  # no default in front of OpenFill's settings
        self.assertEqual(tree(self.profile / "openfill"), settings_before)
        self.assertIn("Keeping OpenFill's settings", out)
        self.assertNotIn(TOKEN, out)
        # First start of the plug-in: the settings arrive, byte for byte.
        paths = Paths.for_profile(self.profile)
        self.assertEqual(paths.config.read_bytes(), (self.profile / "openfill" / "config.json").read_bytes())
        settings = Settings.load(paths.config)
        settings.active_model = "newer"
        settings.save(paths.config)
        newer = paths.config.read_bytes()
        # Installing again (an update) keeps the newer settings; a second start copies nothing.
        out = self.check()
        self.assertIn("Keeping existing config", out)
        self.assertEqual(paths.config.read_bytes(), newer)
        self.assertEqual(Paths.for_profile(self.profile).config.read_bytes(), newer)
        # Uninstalling keeps every setting, OpenFill's folder and the moved plug-in.
        self.check(*self.uninstall_args)
        self.assertFalse(new.exists())
        self.assertEqual(paths.config.read_bytes(), newer)
        self.assertEqual(tree(self.profile / "openfill"), settings_before)
        self.assertEqual(tree(moved), plugin_before)
        # Removing the settings removes Roodini's only.
        self.check(*self.uninstall_args, *self.remove_config_args)
        self.assertFalse((self.profile / "roodini").exists())
        self.assertEqual(tree(self.profile / "openfill"), settings_before)

    def test_migration_sources_are_not_hidden_by_installer_defaults(self):
        for folder, name in (("stable-boy", "config.json"), ("openfill", "hub-selected.json")):
            with self.subTest(folder=folder):
                self.profile = self.tmp / folder / "3.2"
                old = self.profile / folder / name
                old.parent.mkdir(parents=True)
                old.write_text(json.dumps(OLD_CONFIG if name == "config.json" else {"chosen": True}), encoding="utf-8")
                before = old.read_bytes()
                self.assertNotIn(TOKEN, self.check())
                self.assertFalse((self.profile / "roodini" / "config.json").exists())
                self.assertEqual((Paths.for_profile(self.profile).base / name).read_bytes(), before)
                self.assertEqual(old.read_bytes(), before)

    def test_foreign_roodini_target_is_not_replaced_or_uninstalled(self):
        foreign = self.profile / "plug-ins" / "gimp-roodini"
        (foreign / "roodini").mkdir(parents=True)
        (foreign / "roodini" / "__init__.py").write_bytes(b"")
        (foreign / "gimp-roodini.py").write_bytes(b"# Unrelated files\n")
        before = tree(foreign)
        for args in ((), self.uninstall_args):
            result = self.run_installer(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Cannot verify a Roodini plug-in", result.stdout + result.stderr)
            self.assertEqual(tree(foreign), before)

    def test_a_fresh_profile_gets_defaults_in_roodinis_folder(self):
        self.profile.mkdir(parents=True)
        self.check()
        data = json.loads((self.profile / "roodini" / "config.json").read_text(encoding="utf-8"))
        self.assertEqual((data["backend"], data["url"]), ("comfyui", "http://127.0.0.1:8188"))
        self.assertFalse((self.profile / "openfill").exists())

    def test_a_folder_that_is_not_clearly_openfill_is_left(self):
        self.profile.mkdir(parents=True)
        other = self.profile / "plug-ins" / "gimp-openfill"
        other.mkdir(parents=True)
        (other / "gimp-openfill.py").write_text("# someone else's\n", encoding="utf-8")
        before = tree(other)
        out = self.check()
        self.assertEqual(tree(other), before)
        self.assertIn("does not look like an OpenFill plug-in", out)
        self.assertFalse((self.profile / "roodini-backups").exists())

    def test_keep_openfill_leaves_it_installed(self):
        old_profile(self.profile)
        before = tree(self.profile / "plug-ins" / "gimp-openfill")
        self.check(self.keep_args)
        self.assertEqual(tree(self.profile / "plug-ins" / "gimp-openfill"), before)
        self.assertTrue((self.profile / "plug-ins" / "gimp-roodini" / "gimp-roodini.py").is_file())


@unittest.skipUnless(sys.platform == "win32", "install.ps1 is the Windows installer")
class InstallPs1Tests(Installer, unittest.TestCase):
    uninstall_args = ("-Uninstall",)
    remove_config_args = ("-RemoveConfig",)
    keep_args = "-KeepOpenFill"

    def run_installer(self, *args):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("ROODINI_", "OPENFILL_", "GIMP3_")) and k != "HF_TOKEN"}
        env.update(USERPROFILE=str(self.home), APPDATA=str(self.home / "AppData" / "Roaming"),
                   LOCALAPPDATA=str(self.home / "AppData" / "Local"), ROODINI_NO_FIXED_ROOTS="1")
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
             str(ROOT / "install.ps1"), "-ProfileDir", str(self.profile), *args],
            capture_output=True, text=True, env=env, timeout=300, stdin=subprocess.DEVNULL)

    def test_a_link_is_left_as_it_is(self):
        self.profile.mkdir(parents=True)
        target = self.tmp / "a checkout" / "gimp-openfill"
        target.mkdir(parents=True)
        (target / "gimp-openfill.py").write_text("x = 1\n", encoding="utf-8")
        link = self.profile / "plug-ins" / "gimp-openfill"
        link.parent.mkdir(parents=True)
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if made.returncode:
            self.skipTest("no junction here")
        out = self.check()
        self.assertTrue(link.exists())
        self.assertTrue((target / "gimp-openfill.py").is_file())
        self.assertIn("is a link, left as it is", out)
        os.rmdir(link)  # the junction only


def _posix_sh() -> str | None:
    if sys.platform != "win32":
        return shutil.which("sh")
    git_sh = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git" / "bin" / "sh.exe"
    return str(git_sh) if git_sh.is_file() else None


@unittest.skipIf(_posix_sh() is None, "install.sh needs a POSIX shell")
class InstallShTests(Installer, unittest.TestCase):
    uninstall_args = ("--uninstall",)
    remove_config_args = ("--remove-config",)
    keep_args = "--keep-openfill"

    def run_installer(self, *args):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("ROODINI_", "OPENFILL_", "GIMP3_")) and k != "HF_TOKEN"}
        env["HOME"] = self.home.as_posix()
        return subprocess.run([_posix_sh(), (ROOT / "install.sh").as_posix(), "--profile-dir", self.profile.as_posix(),
                               *args], capture_output=True, text=True, env=env, timeout=300,
                              stdin=subprocess.DEVNULL)

    @unittest.skipIf(sys.platform == "win32", "a symlink in a POSIX profile")
    def test_a_symlink_is_left_as_it_is(self):
        self.profile.mkdir(parents=True)
        target = self.tmp / "a checkout" / "gimp-openfill"
        old_profile(self.tmp / "a checkout" / "p")  # a real OpenFill plug-in behind the link
        shutil.move(str(self.tmp / "a checkout" / "p" / "plug-ins" / "gimp-openfill"), str(target))
        (self.profile / "plug-ins").mkdir()
        os.symlink(target, self.profile / "plug-ins" / "gimp-openfill")
        before = tree(target)
        out = self.check()
        self.assertTrue((self.profile / "plug-ins" / "gimp-openfill").is_symlink())
        self.assertEqual(tree(target), before)
        self.assertIn("is a symlink, left as it is", out)


if __name__ == "__main__":
    unittest.main()
