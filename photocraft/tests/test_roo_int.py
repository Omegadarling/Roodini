# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The rename to Roodini (0.49), wave 1 put together: the folder names have one source (places.py) that the profile
copy (profiles.py) reads; OpenFill's program in a shared macOS folder is never copied into Roodini's profile; the
companion's copy hands the old profile to the core before its first Paths.for_profile; the installer writes nothing
into a profile; the version and the What's new section agree.

Temporary folders only: never the real profile, never port 7878, no PhotoCraft."""

import ast
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "photocraft"), str(ROOT / "gimp-roodini"), str(ROOT / "photocraft" / "tests")]
SRC = ROOT / "photocraft"

from roodini_photocraft import __version__, brand, places, profiles, versions  # noqa: E402


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class OnePlaceForFolderNamesTests(unittest.TestCase):
    def test_the_profile_copy_reads_the_installers_folder_names(self):
        self.assertEqual(profiles.WINDOWS_DIRNAME, places.TITLE)
        self.assertEqual(profiles.LEGACY_WINDOWS_DIRNAMES, places.LEGACY_TITLES)
        self.assertEqual(profiles.MAC_DIRNAME, places.TITLE)
        self.assertEqual(profiles.LEGACY_MAC_DIRNAMES, places.LEGACY_TITLES)
        self.assertEqual(profiles.XDG_DIRNAME, places.XDG)
        self.assertEqual(profiles.LEGACY_XDG_DIRNAMES, places.LEGACY_XDG)
        self.assertEqual(profiles.DATA_DIRNAME, places.XDG)

    def test_the_profile_variable_has_the_same_two_names_in_both(self):
        self.assertEqual(places.PROFILE_ENV, (brand.ENV_PREFIX + profiles.PROFILE_ENV,
                                              brand.LEGACY_ENV_PREFIX + profiles.PROFILE_ENV))

    def test_the_windows_profile_is_where_the_installer_says(self):
        home = Path(tempfile.gettempdir()) / "roo-int-home"
        roaming = home / "AppData" / "Roaming"
        self.assertEqual(profiles.default_location(home=home, platform="win32"), roaming / places.TITLE)
        self.assertEqual(profiles.legacy_locations(home=home, platform="win32"),
                         [roaming / name for name in places.LEGACY_TITLES])
        # %APPDATA% when it is set, as OpenFill for PhotoCraft used it
        env = {"APPDATA": str(home / "Roam")}
        self.assertEqual(profiles.default_location(home, "win32", env), home / "Roam" / "Roodini for PhotoCraft")
        self.assertEqual(profiles.legacy_locations(home, "win32", env), [home / "Roam" / "OpenFill for PhotoCraft"])
        # the program folder beside OpenFill's, in %LOCALAPPDATA%
        self.assertEqual(places.windows_home().name, "Roodini for PhotoCraft")
        self.assertEqual([p.name for p in places.legacy_windows_homes()], ["OpenFill for PhotoCraft"])
        self.assertEqual(places.legacy_windows_homes()[0].parent, places.windows_home().parent)
        mac = profiles.default_location(home=home, platform="darwin")
        self.assertEqual(mac, home / "Library" / "Application Support" / places.TITLE)


class MacProgramFolderTests(unittest.TestCase):
    """macOS: the installer puts the program in the profile folder (app/): OpenFill's program stays out of Roodini's."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="roo-int-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.old = self.tmp / "OpenFill for PhotoCraft"
        self.new = self.tmp / "Roodini for PhotoCraft"
        for rel, data in {
            "bar.json": b'{"seenVersion": "0.48.0"}',
            "cloud-keys.json": b'{"x": "fake"}',
            "openfill/config.json": b'{"comfy_dir": "C:/ComfyUI"}',
            "app/openfill_photocraft/__init__.py": b'__version__ = "0.48.0"\n',
            "app/OpenFill for PhotoCraft.pyw": b"# old launcher\n",
            "app.old/openfill_photocraft/__init__.py": b"# older\n",
            "app.new/half.py": b"# an update cut short\n",
            "canvas-reviews/app/notes.json": b"{}",  # an app/ deeper down is the artist's: copied
        }.items():
            path = self.old / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.before = {p.relative_to(self.old).as_posix(): digest(p) for p in self.old.rglob("*") if p.is_file()}

    def test_first_start_copies_the_settings_and_not_the_old_program(self):
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "copied")
        self.assertTrue((self.new / "bar.json").is_file())
        self.assertTrue((self.new / "openfill" / "config.json").is_file())
        self.assertTrue((self.new / "canvas-reviews" / "app" / "notes.json").is_file())
        for program in ("app", "app.old", "app.new"):
            self.assertFalse((self.new / program).exists(), program)
        after = {p.relative_to(self.old).as_posix(): digest(p) for p in self.old.rglob("*") if p.is_file()}
        self.assertEqual(after, self.before)  # the old folder, program included, is left as it was

    def test_after_the_installer_made_roodinis_app_nothing_of_openfills_goes_into_it(self):
        new_app = self.new / "app" / "roodini_photocraft" / "__init__.py"
        new_app.parent.mkdir(parents=True)
        new_app.write_bytes(b'__version__ = "0.49.0"\n')
        moved = profiles.migrate(self.old, self.new)
        self.assertEqual(moved.status, "added")
        self.assertEqual(sorted(p.name for p in (self.new / "app").iterdir()), ["roodini_photocraft"])
        self.assertFalse((self.new / "app" / "openfill_photocraft").exists())
        self.assertTrue((self.new / "bar.json").is_file())
        self.assertEqual(profiles.migrate(self.old, self.new).status, "done before")


class CoreHookTests(unittest.TestCase):
    """profiles.prepare registers OpenFill's profile with the core, so the core settings (openfill/ inside it) reach
    roodini/ on the first Paths.for_profile of the new profile."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="roo-int-core-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_the_core_settings_follow_the_profile_copy(self):
        from roodini import legacy
        from roodini.config import Paths

        old, new = self.tmp / "OpenFill for PhotoCraft", self.tmp / "Roodini for PhotoCraft"
        config = old / "openfill" / "config.json"
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"comfy_dir": "C:/ComfyUI", "hf_token": "hf_fake"}), encoding="utf-8")
        before = digest(config)
        legacy._previous.clear()
        self.addCleanup(legacy._previous.clear)
        used, moved = profiles.prepare(new, old)
        self.assertEqual(used, new)
        self.assertIn(moved.status, ("copied", "added"))
        paths = Paths.for_profile(new)
        self.assertEqual(Path(paths.config), new / "roodini" / "config.json")
        self.assertEqual(digest(new / "roodini" / "config.json"), before)
        self.assertEqual(digest(config), before)


class InstallerWritesNoProfileTests(unittest.TestCase):
    def test_the_installer_never_reads_or_writes_settings(self):
        tree = ast.parse((SRC / "roodini_photocraft" / "install.py").read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        imported = {alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                    for alias in node.names}
        modules = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module}
        for word in ("Paths", "Settings", "for_profile", "default_profile", "ready_profile"):
            self.assertNotIn(word, names | imported, word)
        self.assertFalse({m for m in modules if m.startswith("roodini.") or m == "roodini"}, modules)

    def test_the_old_scripts_are_gone_and_the_new_ones_are_there(self):
        src = SRC
        self.assertTrue((src / "Install Roodini for PhotoCraft.cmd").is_file())
        self.assertTrue((src / "roodini-photocraft.sh").is_file())
        self.assertFalse((src / "Install OpenFill for PhotoCraft.cmd").exists())
        self.assertFalse((src / "openfill-photocraft.sh").exists())


RENAMED_IN = "0.49.0"   # the release that renamed OpenFill for PhotoCraft to Roodini for PhotoCraft


def sections(text: str) -> list[tuple[str, list[str]]]:
    """The changelog's versioned sections in order: (version, its points). A released version's "## [x.y.z] - date"
    heading and its own "### x.y.z" section count once; a heading without a version neither starts nor ends one."""
    found: list[tuple[str, list[str]]] = []
    current = None
    for line in text.splitlines():
        name = versions._section(line)
        if name is not None:
            if not found or found[-1][0] != name:
                found.append((name, []))
            current = found[-1]
        elif current is not None and line.startswith("- "):
            current[1].append(line[2:])
    return found


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.text = (SRC / "CHANGELOG.md").read_text(encoding="utf-8")
        self.sections = sections(self.text)

    def test_the_version_and_the_first_changelog_section_agree(self):
        # The current version is the first section's under [Unreleased], newest first, each with points.
        first = next(line for line in self.text.splitlines() if line.startswith("### "))
        self.assertEqual(first, f"### {__version__}")
        self.assertLess(self.text.index("## [Unreleased]"), self.text.index(first))
        names = [name for name, _ in self.sections]
        self.assertEqual(names[0], __version__)
        self.assertEqual(len(names), len(set(names)), names)
        keys = [versions.version_key(name) for name in names]
        self.assertEqual(keys, sorted(keys, reverse=True), names)
        self.assertTrue(self.sections[0][1], "the current version's section has no points")
        # Every version from the rename on is a plain release after every OpenFill for PhotoCraft version.
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertGreaterEqual(versions.version_key(__version__), versions.version_key(RENAMED_IN))
        self.assertGreater(versions.version_key(__version__), versions.version_key("0.48.0"))

    def test_whats_new_after_an_update_shows_the_first_sections_points(self):
        (_, points), (previous, _) = self.sections[0], self.sections[1]
        news = versions.news(self.text, __version__, seen=previous)
        self.assertEqual(news, [versions._short(point) for point in points[:versions.NEWS_LINES]])
        # Nothing of an older section is shown once its version was seen.
        older = {versions._short(point) for _, older_points in self.sections[1:] for point in older_points}
        self.assertFalse(older & set(news), news)

    def test_the_renames_section_still_says_roodini_first(self):
        self.assertIn(RENAMED_IN, [name for name, _ in self.sections])
        news = versions.news(self.text, RENAMED_IN, seen="0.48.0")
        self.assertTrue(news and "Roodini" in news[0], news)

    def test_the_gimp_core_has_its_own_next_version(self):
        from roodini import __version__ as core

        self.assertEqual(core, "2.0.0-beta.7")
        self.assertNotEqual(core, __version__)


if __name__ == "__main__":
    unittest.main()
