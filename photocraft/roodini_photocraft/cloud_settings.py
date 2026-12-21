# SPDX-License-Identifier: Apache-2.0
"""Per-profile consent. Credentials never go in status, logs, exports or the engine routing file.

Keys live in Roodini's key store (roodini.key_store), entered in Settings only. ``PROVIDERS`` keeps each provider's
old environment variable for the one-time import on the first start of this version; after that environment variables
are ignored. Keys 0.49 and 0.50 saved in cloud-services.json (``protected``, DPAPI without Roodini's entropy) move to
the key store on that first start too, and leave the file.

Automatic has its own switch (``allow_automatic``), off unless the artist turns it on. It lives in a file of its own
(``AUTOMATIC_FILE``), so cloud-services.json stays as older versions read it: an older version started again does not
turn cloud services off (it finds no saved keys, though: they are in the key store). Without that file Automatic stays
on the artist's computers.
Cloud models picked by hand do not depend on it."""

from __future__ import annotations

import base64
import json
import threading
from pathlib import Path

from roodini import key_store, legacy

from .engine_routes import write_json

# id: (name, the environment variable 0.50 and earlier read; now only read once, by the first-start import)
PROVIDERS = {
    "fal": ("fal.ai", "FAL_KEY"),
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY"),
    "openai": ("OpenAI", "OPENAI_API_KEY"),
    "anthropic": ("Anthropic", "ANTHROPIC_API_KEY"),
    "magnific": ("Magnific", "MAGNIFIC_API_KEY"),
    "runware": ("Runware", "RUNWARE_API_KEY"),
    "bananaapi": ("Banana API", "BANANAAPI_API_KEY"),
}
# What a provider is sent, where the Cloud services rows say it (Tk card, Engine panel and browser page).
SENDS = {
    "runware": "Sends your prompt, and the picture, selection and reference pictures when you allow sending them.",
    "bananaapi": "Sends only your prompt; never your picture.",
}
_SWITCHES = ("enabled", "allow_images", "allow_automatic")
AUTOMATIC_FILE = "cloud-automatic.json"


_valid = key_store.valid_key


def _legacy_key(row):
    """The key 0.49 or 0.50 saved in cloud-services.json, or "" (none, or not readable by this Windows user)."""
    try:
        raw = base64.b64decode(row["protected"], validate=True)
    except (ValueError, TypeError):
        return ""
    for entropy in (None, key_store.ENTROPY):
        try:
            key = key_store.dpapi(raw, decrypt=True, entropy=entropy).decode("ascii")
        except (key_store.KeyStoreError, UnicodeDecodeError, OSError):
            continue
        return key if _valid(key) else ""
    return ""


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


def _key(provider, row, store):
    """The provider's key from the key store and where it came from ("saved", or "" for none). Never the
    environment: that was read once, at the first start (``CloudSettings._first_start``)."""
    key = store.get(provider)
    return (key, "saved") if key else ("", "")


class CloudSettings:
    def __init__(self, profile):
        self.path = Path(profile) / "cloud-services.json"
        self.automatic_path = self.path.with_name(AUTOMATIC_FILE)
        # The one key store of this profile, in the core's folder: the Hugging Face key is there too.
        self.store = key_store.shared(Path(profile) / legacy.CORE_DIRNAME)
        self.lock = threading.RLock()
        self._data = _read(self.path)
        self._data.pop("allow_automatic", None)  # only its own file counts
        if self._data and _read_automatic(self.automatic_path):
            self._data["allow_automatic"] = True
        self.revision = 0
        self._menu = None
        self._first_start()

    def _first_start(self):
        """Move keys 0.49 and 0.50 saved here into the key store (saved there with Roodini's entropy, read back, then
        dropped from cloud-services.json; a key this Windows user cannot open stays as it is), then the one-time
        import of the old environment variables. Neither raises: a failure leaves the old copy where it was."""
        rows = self._data.get("providers", {})
        moved = False
        for provider, row in list(rows.items()):
            if not row.get("protected"):
                continue
            key = _legacy_key(row)
            if not key:
                continue
            try:
                if self.store.get(provider) != key:
                    self.store.save(provider, key)
            except key_store.KeyStoreError:
                continue
            rows[provider] = {k: v for k, v in row.items() if k != "protected"}
            moved = True
        if moved:
            try:
                write_json(self.path, {k: v for k, v in self._data.items() if k != "allow_automatic"})
            except OSError:
                pass
        try:
            key_store.import_environment(self.store, {pid: env for pid, (_, env) in PROVIDERS.items()})
        except (key_store.KeyStoreError, OSError):
            pass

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
        """Return only the models a menu shows (cloud_menu), of enabled providers with a key. Never change local
        Automatic's inventory. ``task``: a menu tool, or "instruct" for Edit's models that change the whole picture."""
        from .cloud_models import TOOLS, tool_of

        tool = tool_of(task)
        wanted = TOOLS[tool] if task == tool else (task,)
        with self.lock:
            if not self._data.get("enabled") or (task != "generate" and not self._data.get("allow_images")):
                return []
            menu = self._inventory()
            ready, choices = {}, []
            for key, modes in menu.shown().items():
                row = menu.rows[key]
                if tool not in modes or key in menu.missing or not set(wanted) & set(row["tasks"]):
                    continue
                provider = row["provider"]
                if provider not in ready:
                    config = self._data.get("providers", {}).get(provider, {})
                    ready[provider] = config.get("enabled") and bool(_key(provider, config, self.store)[0])
                if ready[provider]:
                    label = f'{PROVIDERS[provider][0]} · {row["name"]} (cloud)'
                    choices.append((key, label))
            return sorted(choices, key=lambda x: (x[1].casefold(), x[0]))

    def describe(self, model_id):
        """What the menus may know of a model before a run: its tasks and how many reference pictures each takes
        (0 for all while sending pictures is off). None for a model not in the catalog. Reads no key."""
        with self.lock:
            row = self._inventory().rows.get(model_id) if isinstance(model_id, str) else None
            if row is None:
                return None
            pictures = bool(self._data.get("enabled") and self._data.get("allow_images"))
            return {"tasks": list(row["tasks"]), "name": row["name"], "provider": row["provider"],
                    "references": dict(row.get("references") or {}) if pictures else {},
                    "takes_references": bool(row.get("references"))}

    def manual(self, model_id, task, *, pictures=None):
        """Recheck consent when executing. A stale or forged UI choice cannot opt in. ``pictures``: whether the request
        sends any picture (by default every task but Generate does; Generate does with reference pictures)."""
        if pictures is None:
            pictures = task != "generate"
        with self.lock:
            row = self._inventory().require(model_id, task)
            if not self._data.get("enabled"):
                raise ValueError("Turn on cloud services before using a cloud model.")
            if (pictures or task != "generate") and not self._data.get("allow_images"):
                if task == "generate":
                    raise ValueError("Allow sending the image and mask in Cloud services to send reference pictures.")
                raise ValueError("Allow sending the image and mask in Cloud services for this operation.")
            provider = row["provider"]
            config = self._data.get("providers", {}).get(provider, {})
            if not config.get("enabled") or not _key(provider, config, self.store)[0]:
                raise ValueError(f"Enable {PROVIDERS[provider][0]} and add a key in Cloud services.")
            return dict(row)

    def status(self):
        with self.lock:
            rows = {}
            for provider, (name, _env) in PROVIDERS.items():
                row = self._data.get("providers", {}).get(provider, {})
                key, _source = _key(provider, row, self.store)
                # "hint": the last four characters at most, as key_store.KeyStore.describe gives them
                rows[provider] = dict(name=name, configured=bool(key), hint=key[-4:] if len(key) >= 12 else "",
                                      enabled=row.get("enabled", False))
                if provider in SENDS:
                    rows[provider]["sends"] = SENDS[provider]
            problem = self.store.problem()
            return dict(
                enabled=self._data.get("enabled", False),
                allow_images=self._data.get("allow_images", False),
                allow_automatic=self._data.get("allow_automatic", False),
                can_save=not problem,
                storage=self.store.storage(),
                notice=key_store.import_notice(self.store.folder, problem=problem),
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
            keys, forget = {}, []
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
                    keys[provider] = key
                    row.pop("protected", None)  # an old copy this Windows user could not open
                elif change.get("clear"):
                    forget.append(provider)
                    row.pop("protected", None)
                rows[provider] = row
            # Keys go to the key store first (each read back), never into cloud-services.json; a key the store
            # refuses stops the change before the file is written.
            for provider, key in keys.items():
                self.store.save(provider, key)
            for provider in forget:
                self.store.forget(provider)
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
                    key, _ = _key(pid, row, self.store)
                    if key:
                        keys[pid] = key
            return self.revision, keys

    def automatic(self, images=False):
        """The providers Automatic may use now, by name only, never their keys. Reading saved keys can be expensive:
        a caller that asks often keeps the answer until ``revision`` changes."""
        with self.lock:
            return tuple(self.snapshot(images, automatic=True)[1])
