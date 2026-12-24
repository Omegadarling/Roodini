# SPDX-License-Identifier: Apache-2.0
"""0.52.1: PhotoCraft's Windows installer suggests "Only for me", and Roodini looked everywhere but there."""

import contextlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import roodini_photocraft.__main__ as start  # noqa: E402
from roodini_photocraft import photocraft_files  # noqa: E402

PLACES = (  # as PhotoCraft's installers leave it
    ("since 0.17, only for me", "{local}/Programs/ArtCraft/PhotoCraft"),
    ("since 0.17, for everyone", "{programs}/ArtCraft/PhotoCraft"),
    ("up to 0.16, for everyone", "{programs}/PhotoCraft"),
    ("up to 0.16, only for me", "{local}/Programs/PhotoCraft"),
    ("the portable zip", "{home}/Downloads/photocraft-0.24.6-windows-x64-portable"),
    ("the zip's folder in a folder", "{home}/Downloads/photocraft-0.24.6-windows-x64-portable/photocraft-0.24.6"),
)


class FindsPhotoCraft(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.at = {"home": self.root / "home", "local": self.root / "home/AppData/Local", "programs": self.root / "Programs"}
        for path in self.at.values():
            path.mkdir(parents=True, exist_ok=True)
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(os.environ, {
            "USERPROFILE": str(self.at["home"]), "HOME": str(self.at["home"]), "LOCALAPPDATA": str(self.at["local"]),
            "APPDATA": str(self.root / "home/AppData/Roaming"),
            "PROGRAMFILES": str(self.at["programs"]), "PROGRAMW6432": str(self.at["programs"])}))
        self.installer = stack.enter_context(patch.object(photocraft_files, "installer_path", return_value=""))
        self.registry = stack.enter_context(patch.object(photocraft_files, "registry_paths", return_value=[]))

    def installed(self, folder):
        program = Path(folder) / "photocraft.exe"
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_bytes(b"MZ")
        program.chmod(0o755)
        return program

    def there(self):
        """What the search finds of this made-up computer (a real portable copy in C: is no part of it)."""
        return [path for path in photocraft_files.windows_places(self.at["home"])
                if path.is_file() and self.root in path.parents]

    def test_in_every_folder_its_installers_use(self):
        for name, folder in PLACES:
            with self.subTest(name):
                program = self.installed(folder.format(**self.at))
                self.assertEqual(self.there(), [program])
                program.unlink()

    def test_in_a_folder_of_the_users_choice(self):
        program = self.installed(self.root / "my apps/PC")
        self.assertEqual(self.there(), [])
        self.installer.return_value = str(program)
        self.assertEqual(self.there(), [program])
        self.installer.return_value, self.registry.return_value = "", [str(program)]
        self.assertEqual(self.there(), [program])

    @unittest.skipUnless(sys.platform == "win32", "PhotoCraft's Windows installer")
    def test_the_command_that_starts_it(self):
        program = self.installed(self.at["local"] / "Programs/ArtCraft/PhotoCraft")
        with patch.object(start.shutil, "which", return_value=None):
            os.environ.pop("PHOTOCRAFT_BIN", None)
            self.assertEqual(start.find_photocraft(None), [str(program)])


class WhatWindowsKnows(unittest.TestCase):
    def test_the_registry_of_this_user_comes_first(self):
        keys = {("me", "Software/PhotoCraft"): {"InstallDir": "C:/me/PhotoCraft/"},
                ("all", "Software/PhotoCraft"): {"InstallDir": "C:/all/PhotoCraft"},
                ("all", "Software/Microsoft/Windows/CurrentVersion/App Paths/photocraft.exe"):
                    {"": '"C:/all/PhotoCraft/photocraft.exe"'}}

        def opened(hive, name, _reserved, _access):
            values = keys.get((hive, name.replace("\\", "/")))
            if values is None:
                raise OSError(2, "not there")
            return contextlib.nullcontext(values)

        winreg = SimpleNamespace(HKEY_CURRENT_USER="me", HKEY_LOCAL_MACHINE="all", KEY_WOW64_64KEY=0, KEY_WOW64_32KEY=0,
                                 KEY_READ=0, OpenKey=opened, QueryValueEx=lambda values, name: (values[name], 1))
        with patch.dict(sys.modules, winreg=winreg):
            found = photocraft_files.registry_paths()
        self.assertEqual([Path(path) for path in dict.fromkeys(map(Path, found))],
                         [Path("C:/me/PhotoCraft/photocraft.exe"), Path("C:/all/PhotoCraft/photocraft.exe")])

    @unittest.skipUnless(sys.platform == "win32", "Windows Installer")
    def test_asking_windows_installer_never_fails(self):
        with patch.object(photocraft_files, "COMPONENT", "{00000000-0000-0000-0000-000000000000}"):
            self.assertEqual(photocraft_files.installer_path(), "")
        self.assertIsInstance(photocraft_files.installer_path(), str)


if __name__ == "__main__":
    unittest.main()
