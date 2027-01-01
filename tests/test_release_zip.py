# SPDX-License-Identifier: Apache-2.0
"""The release zip holds what a user needs and nothing else."""

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_release_zip  # noqa: E402


class ReleaseZipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.zip = make_release_zip.build(Path(self.tmp.name), "9.9.9")
        self.names = zipfile.ZipFile(self.zip).namelist()

    def tearDown(self):
        self.tmp.cleanup()

    def test_single_top_folder_with_the_needed_files(self):
        self.assertEqual(self.zip.name, "roodini-9.9.9.zip")
        for need in (
            "Install Roodini for GIMP.cmd",
            "install.ps1",
            "install.sh",
            "README.md",
            "LICENSE",
            "models/catalog.json",
            "models/comfy_setup.json",
            "gimp-roodini/gimp-roodini.py",
            "gimp-roodini/roodini/comfy_setup.py",
        ):
            self.assertIn(need, self.names)

    def test_plugin_folder_is_complete_on_its_own(self):
        for need in (
            "gimp-roodini/gimp-roodini.py",
            "gimp-roodini/roodini/__init__.py",
            "gimp-roodini/models/catalog.json",
            "gimp-roodini/models/comfy_setup.json",
            "gimp-roodini/README.md",
            "gimp-roodini/LICENSE",
        ):
            self.assertIn(need, self.names)

    def test_bundled_catalog_is_found_and_valid(self):
        sys.path.insert(0, str(ROOT / "gimp-roodini"))
        from roodini import catalog

        with tempfile.TemporaryDirectory() as out:
            with zipfile.ZipFile(self.zip) as zf:
                zf.extractall(out)
            plugin = Path(out) / "gimp-roodini"
            self.assertEqual(catalog.catalog_search_paths(plugin)[0], plugin / "models" / "catalog.json")
            self.assertTrue(catalog.load_catalog(plugin_dir=plugin))

    def test_no_tests_evidence_or_caches(self):
        for n in self.names:
            self.assertNotRegex(n, r"/(tests|evidence|screenshots|__pycache__)/")
            self.assertFalse(n.endswith(".pyc"))
            self.assertNotIn("RESUME", n)

    def test_scripts_are_crlf(self):
        data = zipfile.ZipFile(self.zip).read("Install Roodini for GIMP.cmd")
        self.assertIn(b"\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_entry_point_and_install_sh_stay_executable(self):
        # GIMP on Linux and macOS does not load a plug-in whose entry point is not executable.
        with zipfile.ZipFile(self.zip) as zf:
            for name in ("gimp-roodini/gimp-roodini.py", "install.sh"):
                # Archive Utility (Finder) applies the mode only with the regular-file type bits set.
                self.assertEqual(zf.getinfo(name).external_attr >> 16, 0o100755, name)
            self.assertEqual(zf.getinfo("README.md").external_attr >> 16, 0o100644)
            self.assertEqual({i.create_system for i in zf.infolist()}, {3}, "unzip takes no rights from a ZIP that says MS-DOS")

    def test_no_openfill_names_and_the_registration_module_ships(self):
        # The rename to Roodini: the old plug-in folder, entry and installer are not in the zip under their old
        # names (GIMP would load a second plug-in), and the module that keeps the old procedure ids is.
        self.assertFalse([n for n in self.names if "gimp-openfill" in n or n.startswith("Install OpenFill")])
        self.assertIn("gimp-roodini/roodini/registration.py", self.names)
        self.assertIn("gimp-roodini/roodini/legacy.py", self.names)

    def test_version_comes_from_the_package(self):
        self.assertRegex(make_release_zip.read_version(), r"^\d+\.\d+\.\d+")


if __name__ == "__main__":
    unittest.main()
