# SPDX-License-Identifier: Apache-2.0
"""Per-profile consent. Credentials never go in status, logs, exports or the engine routing file.

Automatic has its own switch (``allow_automatic``), off unless the artist turns it on. It lives in a file of its own
(``AUTOMATIC_FILE``), so cloud-services.json stays exactly as older versions read it: an older OpenFill started again
neither turns cloud services off nor drops saved keys. Without that file Automatic stays on the artist's computers.
Cloud models picked by hand do not depend on it."""

from __future__ import annotations

import base64
import ctypes
import json
import os
import threading
from pathlib import Path

from .engine_routes import write_json

PROVIDERS = {
    "fal": ("fal.ai", "FAL_KEY"),
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY"),
    "openai": ("OpenAI", "OPENAI_API_KEY"),
    "anthropic": ("Anthropic", "ANTHROPIC_API_KEY"),
    "magnific": ("Magnific", "MAGNIFIC_API_KEY"),
}
_SWITCHES = ("enabled", "allow_images", "allow_automatic")
AUTOMATIC_FILE = "cloud-automatic.json"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("address", ctypes.c_void_p)]


def _protect(data: bytes, *, decrypt=False) -> bytes:
    """Use the signed-in Windows user's DPAPI key, without prompts or machine-wide access."""
    if os.name != "nt":
        raise ValueError("Use an environment variable for this key.")
    source = ctypes.create_string_buffer(data)
    raw = _Blob(len(data), ctypes.addressof(source))
    result = _Blob()
    library = ctypes.windll.crypt32
    operation = library.CryptUnprotectData if decrypt else library.CryptProtectData
    if not operation(ctypes.byref(raw), None, None, None, None, 1, ctypes.byref(result)):
        raise ValueError("Could not access this Windows user's protected key.")
    try:
        return ctypes.string_at(result.address, result.size)
    finally:
        ctypes.memset(result.address, 0, result.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.address))


def _valid(key):
    return isinstance(key, str) and 0 < len(key) <= 4096 and all(33 <= ord(c) <= 126 for c in key)


def _check_fields(data, valid):
    if not isinstance(data, dict) or set(data) - set(valid):
        raise ValueError("Unknown cloud option.")
    for key in (*_SWITCHES, "clear"):
        if key in data and not isinstance(data[key], bool):
            raise ValueError("A cloud switch must be on or off.")


def _read(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        _check_fields(data, {*_SWITCHES, "providers"})
        items = data.get("providers", {})
        _check_fields(items, PROVIDERS)
        for row in items.values():
            _check_fields(row, {"enabled", "protected"})
            if "protected" in row and not isinstance(row["protected"], str):
                return {}
        return data
    except (OSError, ValueError, RecursionError):
        return {}


def _read_automatic(path):
    """Whether Automatic may use paid services. A missing or damaged file means no."""
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    return isinstance(data, dict) and data.get("allow_automatic") is True


def _key(provider, row):
    if row.get("protected"):
        try:
            key = _protect(base64.b64decode(row["protected"], validate=True), decrypt=True).decode("ascii")
        except (ValueError, OSError):
            return "", "saved"
        return (key if _valid(key) else ""), "saved"
    value = os.environ.get(PROVIDERS[provider][1], "").strip()
    return (value, "environment") if _valid(value) else ("", "")


class CloudSettings:
    def __init__(self, profile):
        self.path = Path(profile) / "cloud-services.json"
        self.automatic_path = self.path.with_name(AUTOMATIC_FILE)
        self.lock = threading.RLock()
        self._data = _read(self.path)
        self._data.pop("allow_automatic", None)  # only its own file counts
        if self._data and _read_automatic(self.automatic_path):
            self._data["allow_automatic"] = True
        self.revision = 0
        self._menu = None

    def _inventory(self):
        if self._menu is None:
            from .cloud_menu import CloudMenu

            self._menu = CloudMenu(self.path.parent)
        return self._menu

    def model_status(self):
        from .cloud_menu import REFRESHABLE

        with self.lock:
            return dict(self.status(), models=self._inventory().status(),
                        refreshable=list(REFRESHABLE), revision=self.revision)

    def set_model(self, model_id, modes):
        """Add, change visibility or remove. Never enable a provider as a side effect."""
        with self.lock:
            self._inventory().set_model(model_id, modes)
            self.revision += 1
            return self.model_status()

    def refresh_models(self, provider):
        from . import cloud_catalog
        from .cloud_menu import REFRESHABLE

        if provider not in REFRESHABLE:
            raise ValueError("This provider uses the included catalog.")
        # No lock, credential access or user content during public catalog discovery.
        try:
            inventory = cloud_catalog.discover(provider)
            with self.lock:
                self._inventory().update(provider, inventory)
                self.revision += 1
                return self.model_status()
        except Exception:  # noqa: BLE001 - don't expose provider responses
            raise RuntimeError("Could not refresh the model list. Your saved choices are unchanged.") from None

    def choices(self, task):
        """Return only explicit, enabled additions. Never change local Automatic's inventory."""
        with self.lock:
            if not self._data.get("enabled") or (task != "generate" and not self._data.get("allow_images")):
                return []
            menu = self._inventory()
            ready, choices = {}, []
            for key, modes in menu.added.items():
                if task not in modes or key in menu.missing:
                    continue
                row = menu.rows[key]
                provider = row["provider"]
                if provider not in ready:
                    config = self._data.get("providers", {}).get(provider, {})
                    ready[provider] = config.get("enabled") and bool(_key(provider, config)[0])
                if ready[provider]:
                    label = f'{PROVIDERS[provider][0]} · {row["name"]} (cloud)'
                    choices.append((key, label))
            return sorted(choices, key=lambda x: (x[1].casefold(), x[0]))

    def manual(self, model_id, task):
        """Recheck consent when executing. A stale or forged UI choice cannot opt in."""
        with self.lock:
            row = self._inventory().require(model_id, task)
            if not self._data.get("enabled"):
                raise ValueError("Turn on cloud services before using a cloud model.")
            if task != "generate" and not self._data.get("allow_images"):
                raise ValueError("Allow sending the image and mask in Cloud services for this operation.")
            provider = row["provider"]
            config = self._data.get("providers", {}).get(provider, {})
            if not config.get("enabled") or not _key(provider, config)[0]:
                raise ValueError(f"Enable {PROVIDERS[provider][0]} and add a key in Cloud services.")
            return dict(row)

    def status(self):
        with self.lock:
            rows = {}
            for provider, (name, env) in PROVIDERS.items():
                row = self._data.get("providers", {}).get(provider, {})
                key, source = _key(provider, row)
                rows[provider] = dict(
                    name=name, env=env, configured=bool(key), source=source, enabled=row.get("enabled", False)
                )
            return dict(
                enabled=self._data.get("enabled", False),
                allow_images=self._data.get("allow_images", False),
                allow_automatic=self._data.get("allow_automatic", False),
                can_save=os.name == "nt",
                providers=rows,
            )

    def configure(self, patch):
        _check_fields(patch, {*_SWITCHES, "providers"})
        changes = patch.get("providers", {})
        _check_fields(changes, PROVIDERS)
        with self.lock:
            data = {**self._data, **patch}
            automatic = bool(data.pop("allow_automatic", False))  # saved in its own file, below
            rows = dict(self._data.get("providers", {}))
            for provider, change in changes.items():
                _check_fields(change, {"enabled", "key", "clear"})
                row = dict(rows.get(provider, {}))
                if "enabled" in change:
                    row["enabled"] = change["enabled"]
                key = change.get("key", "")
                if not isinstance(key, str):
                    raise ValueError("Enter a valid API key.")
                key = key.strip()
                if key:
                    if change.get("clear") or not _valid(key):
                        raise ValueError("Enter a valid API key or forget the saved key.")
                    row["protected"] = base64.b64encode(_protect(key.encode("ascii"))).decode("ascii")
                elif change.get("clear"):
                    row.pop("protected", None)
                rows[provider] = row
            data["providers"] = rows
            write_json(self.path, data)
            if automatic:
                write_json(self.automatic_path, {"allow_automatic": True})
            else:
                self.automatic_path.unlink(missing_ok=True)
            self._data = {**data, "allow_automatic": True} if automatic else data
            self.revision += 1
            return self.status()

    def snapshot(self, images=False, *, automatic=False):
        """Never fetch credentials when the master switch, the required image permission or, for a job Automatic
        routes (``automatic``), its own switch is off."""
        with self.lock:
            if (not self._data.get("enabled") or (images and not self._data.get("allow_images"))
                    or (automatic and not self._data.get("allow_automatic"))):
                return self.revision, {}
            keys = {}
            for pid, row in self._data.get("providers", {}).items():
                if row.get("enabled"):
                    key, _ = _key(pid, row)
                    if key:
                        keys[pid] = key
            return self.revision, keys

    def automatic(self, images=False):
        """The providers Automatic may use now, by name only, never their keys. Reading saved keys can be expensive:
        a caller that asks often keeps the answer until ``revision`` changes."""
        with self.lock:
            return tuple(self.snapshot(images, automatic=True)[1])
