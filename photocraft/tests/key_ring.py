# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Import this in a test that makes a CloudSettings or starts the launcher: then it never asks for real keys.

On Windows the keys lie in the profile's folder, so a made-up profile has a store of its own. A Mac has one Keychain and
Linux one key ring for everything: there a test would read the keys of the person who runs it, and write over them. So
on those a stand-in takes the place of both, one for each profile's folder, as on Windows. The stores themselves are
tested in test_keys_store.py."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT.parent / "gimp-roodini")]
try:
    from roodini import key_store
finally:
    del sys.path[:3]


class Ring:
    """The keys of one folder, in memory."""

    kind = "macos" if sys.platform == "darwin" else "linux"
    rings: dict[str, dict[str, str]] = {}

    def __init__(self, folder):
        self.keys = self.rings.setdefault(os.path.realpath(folder), {})

    def problem(self):
        return ""

    def stamp(self):
        return None

    def read(self, name):
        return self.keys.get(name, "")

    def write(self, name, value):
        self.keys[name] = value

    def delete(self, name):
        self.keys.pop(name, None)


if os.name != "nt":
    key_store.default_backend = Ring
