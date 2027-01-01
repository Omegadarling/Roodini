# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The companion's page and JSON API on 127.0.0.1 (standard library only).

Every request must carry the session key the launcher put in the page's URL, so
another local program cannot drive PhotoCraft through it.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import secrets
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from roodini import catalog as cat
from roodini.backend import BackendError
from roodini.config import normalize_model_modes, normalize_panel_layout, row_visible, validate_fibo_settings
from roodini.supervisor import read_json, write_json

from . import __version__, brand, generate, guide, layer_scope, tips, updates
from .references import MAX_UPLOAD
from .selection import saved_grow_pixels
from .selection_advice import area_label
from .service import Service
from .wevisone import DEEPEST

STATIC = Path(__file__).with_name("static")


def _said(err: BaseException) -> str:
    """An error in the companion's own plain words (outcome.explain), never GIMP's menus."""
    from . import outcome

    return outcome.explain(err).text


def _generate_default(rows) -> str:
    """The model Generate offers first among these rows (the page remembers the artist's own pick)."""
    return generate.default_model(model_id for model_id, _name in generate.models(rows))

# Settings the page may change (the rest stay in config.json).
EDITABLE = {
    "comfy_dir": str,
    "autostart": bool,
    "idle_timeout_minutes": int,
    "extra_server_args": str,
    "steps": int,
    "cfg": float,
    "grow_percent": float,
    "feather_percent": float,
    "auto_feather": bool,
    "auto_feather_percent": float,
    "fibo_edit_mode": str,
    "fibo_context_mode": str,
    "fibo_context_percent": float,
    "fibo_boundary_match": bool,
    "fibo_boundary_strength": float,
    "debug": bool,
}

# The two checkboxes both panels show, under the names the native panel has always saved them by: Remove's
# "With its shadow and reflection" and Select's "With its attached parts". Each is on until it is unticked. The third
# is the layer choice of Edit, Remove, Expand and Generate on a layer (layer_scope.OPTION): on is "This layer and what
# is below it", off "Whole picture".
PANEL_OPTIONS = ("removeCast", "selectWhole", layer_scope.OPTION)
# Select's slider, how much a click takes: 0, the whole thing, until it is moved, up to its last place.
PANEL_STEPS = {"selectDepth": DEEPEST}
# The browser view's tools under the names layer_scope.view knows them by.
SCOPE_MODES = {"edit": "fill", "fill": "fill", "remove": "remove", "expand": "expand", "generate": "generate"}
OPTIONS_FILE = "panel-options.json"  # in the profile, beside selection-settings.json
NATIVE_FILE = "bar.json"  # the native panel's own file, where they were first kept


def _options_path(service) -> Path | None:
    """The shared options' file in the companion's profile; None when the service has no profile."""
    try:
        return Path(getattr(getattr(service, "bridge", None), "profile", None)) / OPTIONS_FILE
    except TypeError:  # a stand-in service, as the unit tests use: the options then last for the session
        return None



def _hint4(value: Any) -> str:
    """At most the last four characters of a key, and only when the key is long enough to keep the rest unknown."""
    return value[-4:] if isinstance(value, str) and len(value) >= 4 else ""


def _is_option(name: str, value: Any) -> bool:
    """Whether ``value`` can be the shared option ``name``: on or off, or a place of the slider."""
    return type(value) is bool if name in PANEL_OPTIONS else (
        name in PANEL_STEPS and type(value) is int and 0 <= value <= PANEL_STEPS[name])


class Api:
    def __init__(self, service: Service) -> None:
        self.service = service
        self.key = secrets.token_urlsafe(24)
        self.on_show = None  # brings the Roodini bar up (set by the launcher)
        self.closing = None  # whether PhotoCraft was closed (set by the launcher): this Roodini is about to go too
        self._pick = {"seq": 0, "action": ""}  # the last Filter menu pick, for the page
        self._preferences_lock = threading.Lock()
        self._options_path = _options_path(service)
        self.options = self._saved_options()  # what either panel last chose for PANEL_OPTIONS

    def pick(self, action: str) -> None:
        self._pick = {"seq": self._pick["seq"] + 1, "action": action}

    # the options both panels share ----------------------------------------------------

    def _saved_options(self) -> dict[str, bool | int]:
        """The choices saved so far. One that only the native panel's own file holds still counts, so a
        box unticked there before both panels shared it stays unticked in the browser view too."""
        if self._options_path is None:
            return {}
        found: dict[str, bool | int] = {}
        for path in (self._options_path.with_name(NATIVE_FILE), self._options_path):  # the shared file wins
            stored = read_json(path)
            if isinstance(stored, dict):
                found.update({name: stored[name] for name in (*PANEL_OPTIONS, *PANEL_STEPS)
                              if _is_option(name, stored.get(name))})
        return found

    def option(self, name: str, default: bool | int = True) -> bool | int:
        """Whether a shared checkbox is ticked, or where the slider stands; ``default`` while neither panel has saved it."""
        return self.options.get(name, default)

    def set_options(self, values: dict[str, Any]) -> dict[str, bool | int]:
        """Keep what a panel's checkbox or slider was set to, for both panels and for the next start."""
        if not isinstance(values, dict) or not values or not all(_is_option(*one) for one in values.items()):
            raise ValueError("Each option must be on or off, or a place of its slider.")
        with self._preferences_lock:
            options = {**self.options, **values}
            if options != self.options:
                self.options = options
                if self._options_path is not None:
                    try:
                        write_json(self._options_path, options)
                    except OSError:
                        pass  # it still holds for both panels until the companion closes
        return {**{name: self.option(name) for name in PANEL_OPTIONS}, **{name: self.option(name, 0) for name in PANEL_STEPS}}

    # GET ------------------------------------------------------------------------------

    def state(self, mode="edit") -> dict[str, Any]:
        app = self.service.app_for(mode) if hasattr(self.service, "routes") else self.service.app
        selecting = mode == "select"
        # For Select an engine that answers is enough, also without a folder of it. On another computer nothing is
        # asked: a pick says what is missing there.
        there = (app.settings.remote_fibo or app.comfy_ready()) if selecting else _comfy_set(app)
        ready = selecting or there
        pc = self.service.photocraft()
        area = area_label(getattr(self.service, "bridge", None), pc)
        on_layer = self.option(layer_scope.OPTION)
        scope = layer_scope.view(pc, SCOPE_MODES.get(mode, ""), on_layer).as_dict()
        pc = {key: value for key, value in pc.items() if key != "layers"} if isinstance(pc, dict) else pc
        from .engine_link import tool_state
        from .engine_routes import mode_for

        try:
            computer = tool_state(self.service, mode_for(mode), {"comfy_ok": there})
            told = {"state": computer.state, "words": computer.words, "sentence": computer.sentence,
                    "name": computer.name, "tone": computer.tone or computer.state}
        except (ValueError, AttributeError, TypeError):  # an unknown mode or an older service
            told = None
        return {
            "computer": told,
            "version": __version__,
            "job": self.service.state.snapshot(),
            "photocraft": dict(pc, selectionPercent=area) if area else pc,
            "busy": self.service.busy(),
            "remoteFibo": app.settings.remote_fibo,
            "backendUrl": app.settings.url if app.settings.remote_fibo else "",
            "backendSource": app.settings.fibo_source if app.settings.remote_fibo else "",
            "backendName": app.source_label() if app.settings.remote_fibo else "",
            "sharedRemote": self.service.app.settings.remote_fibo,
            "sharedSource": self.service.app.settings.fibo_source,
            "engineRouting": self.service.routes.describe() if hasattr(self.service, "routes") else None,
            "selectionGrowPixels": saved_grow_pixels(
                getattr(getattr(self.service, "selection", None), "grow_pixels", None)
            ),
            "removeCast": self.option("removeCast"),
            "selectWhole": self.option("selectWhole"),
            "selectDepth": self.option("selectDepth", 0),
            "layerAndBelow": on_layer,
            "layerScope": scope,
            "activeModel": "" if selecting else app.active_model_id(),
            "comfyReady": ready,
            "comfyProblem": "" if ready else _comfy_problem(app),
            "setup": self.service.setup_progress() if app is self.service.app else None,
            "update": self.update(),
            "pick": self._pick,
        }

    def update(self, body: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """A newer Roodini (updates.Updates.state), after what ``body`` asks for: look, get, stop, back, or the two choices."""
        mine = getattr(self.service, "updates", None)
        if not isinstance(mine, updates.Updates):
            return None
        do = (body or {}).get("do")
        if do == "look":
            mine.look()
        elif do == "stop":
            mine.stop()
        elif do in ("get", "back") and (why := updates.not_now(self.service)):
            raise RuntimeError(why)
        elif do == "back":
            mine.go_back()
        elif do == "get":
            if not (mine.is_sure() and mine.leave()):
                mine.get(then=lambda: updates.not_now(self.service) or mine.leave())
        elif body:
            mine.choose(**{name: body[name] for name in ("look", "auto") if isinstance(body.get(name), bool)})
        return mine.state()

    def models(self, mode="edit") -> dict[str, Any]:
        from .removal_advice import removal_scenes

        app = self.service.app_for(mode) if hasattr(self.service, "routes") else self.service.app
        source_id = app.settings.fibo_source if app.settings.remote_fibo else ""
        none = generate.no_models(bool(app.settings.remote_fibo))  # Generate's setup card, for this kind of engine
        if mode == "select":
            return {"rows": [], "removalScenes": [], "source": source_id, "hardware": "WeVisOne-VL"}
        try:
            rows = app.model_rows(app.server_model_files())
        except Exception as err:  # noqa: BLE001
            return {
                "rows": [],
                "removalScenes": removal_scenes([], app.settings.remote_fibo),
                "error": _said(err),
                "source": source_id,
                "generateDefault": "",
                "generateNone": none,
            }
        available = [
            r["id"]
            for r in rows
            if row_visible(r, "remove")
            and r["installed"]
            and r["runnable"]
            and "remove" in r["capabilities"]
            and not r["missing_nodes"]
            and not r["missing_models"]
        ]
        scenes = removal_scenes(available, app.settings.remote_fibo)
        status = app.task_status()
        current = status.get("current") or {}
        from .modelinfo import hardware_line, tell_states

        pending = tell_states(app, rows, status)
        if app.settings.remote_fibo:
            if source_id != app.settings.fibo_source:
                rows, source_id = [], app.settings.fibo_source
                scenes = removal_scenes([], True)
            from . import edit_plan

            editors = {r["id"] for r in rows if row_visible(r, "edit") and r["installed"] and r["runnable"]
                       and "fill" in r["capabilities"] and not r["missing_nodes"] and not r["missing_models"]}
            return {
                "rows": rows,
                "removalScenes": scenes,
                "autoEdit": edit_plan.offered(editors),  # the Model menu's Automatic, when its models are here
                "current": current,
                "pending": pending,
                "source": source_id,
                "hardware": f"{app.source_label()} · ComfyUI",
                "generateDefault": _generate_default(rows),
                "generateNone": none,
            }
        hw = None
        try:
            from roodini import hardware

            detected = hardware.detect(app.models_root, app.server.url())
            hw = hardware_line(detected)
            if detected.is_amd:
                cat.add_amd_notes(rows, app.catalog)  # what may not work on an AMD card
        except Exception:  # noqa: BLE001
            hw = None
        return {"rows": rows, "removalScenes": scenes, "current": current, "pending": pending, "hardware": hw,
                "generateDefault": _generate_default(rows), "generateNone": none}

    def thumbnail(self, index: int) -> bytes:
        """A small JPEG of variation ``index`` of the last job (for the page's picker): the changed area with this
        result, as the toolbars' thumbnails show it (canvas_results._view); the result alone without a kept original."""
        layers = tuple(self.service.layers)
        if not 0 <= index < len(layers):
            return b""
        import io

        from PIL import Image

        from . import spot

        layer = layers[index]
        im = None
        review = getattr(self.service, "review", None)
        try:
            if isinstance(review, spot.Review):
                box = spot.view_box(review.spot, (320, 240), review.area)
                im = review.picture(layer, box, spot.fit(box, (320, 240)))
        except Exception:  # noqa: BLE001 - the result alone, as before
            im = None
        if im is None:
            im = Image.frombytes("RGBA", (layer.origin.width, layer.origin.height), layer.rgba).convert("RGB")
            im.thumbnail((320, 240))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        return buf.getvalue()

    def settings(self) -> dict[str, Any]:
        s = self.service.app.settings
        return {k: getattr(s, k) for k in EDITABLE}

    def layout(self):
        return normalize_panel_layout(self.service.app.settings.panel_layout)

    def _save_preference(self, key, value, **related):
        app = self.service.app
        settings = app.settings
        changes = {key: value, **related}
        previous = {k: getattr(settings, k) for k in changes}
        for k, v in changes.items():
            setattr(settings, k, v)
        try:
            settings.save(app.paths.config)
        except OSError:
            for k, v in previous.items():
                setattr(settings, k, v)
            raise

    def pictures(self) -> dict[str, Any]:
        """What Roodini keeps in ComfyUI's folders on this computer, as the Computer card shows it."""
        return self.service.old_pictures()

    def token_status(self) -> dict[str, Any]:
        """The Hugging Face key as the page may see it: saved or not, the last four characters at most."""
        try:
            info = self.service.app.hf_key_status()
        except Exception:  # noqa: BLE001 - never echo a storage error
            info = {}
        if not isinstance(info, dict):
            info = {}
        return {"ok": True, "saved": bool(info.get("saved")), "hint": _hint4(info.get("hint", "")),
                "can_save": info.get("can_save", True) is not False, "problem": str(info.get("problem") or "")}

    def sources(self) -> dict[str, Any]:
        from roodini.sources import list_sources

        selected = self.service.app.settings.fibo_source
        return {
            "selected": selected,
            "sources": [
                dict(item, name=item["label"], selected=item["id"] == selected)
                for item in list_sources(self.service.app.settings.comfy_servers)
            ],
        }

    def uninstall_plan(self, model_id: str) -> dict[str, Any]:
        """What the page asks before a model is deleted: the files that go, and the words. When none goes, ``says`` tells why."""
        said = self.service.app.uninstall_plan(model_id)
        return {"goes": said.goes, "ask": said.ask, "says": said.says}

    # POST -----------------------------------------------------------------------------

    @staticmethod
    def _for_a_model(do, *args) -> Any:
        """Something the list of models asks for. Its answer is about that model, not about a picture (:func:`_said`)."""
        try:
            return do(*args)
        except BackendError as err:
            raise RuntimeError(str(err)) from None

    def cloud(self, changes: dict[str, Any] | None = None) -> dict[str, Any]:
        """The page gets key availability only, even if the service adds new private fields."""
        try:
            if changes is None:
                status = self.service.cloud_status()
            else:
                with self._preferences_lock:
                    status = self.service.configure_cloud(changes)
            # "hint" is at most the last four characters of a saved key (key_store.KeyStore.describe).
            fields = ("name", "enabled", "configured", "hint", "sends")
            return {
                "enabled": status["enabled"],
                "allow_images": status["allow_images"],
                "allow_automatic": bool(status.get("allow_automatic", False)),
                "can_save": status["can_save"],
                "storage": str(status.get("storage") or ""),
                "notice": str(status.get("notice") or ""),
                "providers": {
                    provider: {k: _hint4(entry[k]) if k == "hint" else entry[k] for k in fields if k in entry}
                    for provider, entry in status["providers"].items()
                },
            }
        except Exception:  # noqa: BLE001 - do not echo a storage, validation or credential error to the page
            raise RuntimeError("Cloud settings unavailable. Check the key and wait for any active job.") from None

    def cloud_models(self, changes=None):
        """Only public catalog fields cross the browser boundary, never credentials or endpoints."""
        cloud = self.service.cloud
        if changes is None:
            data = cloud.model_status()
        elif set(changes) == {"refresh"}:
            data = cloud.refresh_models(changes["refresh"])
        elif set(changes) == {"id", "modes"}:
            with self._preferences_lock:
                if self.service.busy():
                    raise RuntimeError("Wait for the current job before changing the cloud menu.")
                data = cloud.set_model(changes["id"], changes["modes"])
        else:
            raise ValueError("Unknown model setting.")
        return {
            "enabled": data["enabled"],
            "allow_images": data["allow_images"],
            "revision": data["revision"],
            "refreshable": data["refreshable"],
            "providers": {
                pid: {k: entry[k] for k in ("name", "enabled", "configured")}
                for pid, entry in data["providers"].items()
            },
            "models": [
                {k: entry[k] for k in ("id", "provider", "name", "tasks", "added", "modes", "available")}
                for entry in data["models"]
            ],
        }

    def _all_model_scopes(self, body):
        """Change the scope of one inventory using one settings write, without rescanning its server."""
        per_mode = body.get("perMode")
        supplied = body.get("models")
        if set(body) != {"perMode", "models"} or not isinstance(per_mode, bool) or not supplied:
            raise ValueError("Choose a visibility scope for the installed models.")
        supported = normalize_model_modes(supplied)
        if not isinstance(supplied, dict) or len(supported) != len(supplied) or any(
            not modes or model_id.startswith("cloud:") for model_id, modes in supported.items()
        ):
            raise ValueError("Choose installed models with supported tools.")
        with self._preferences_lock:
            settings = self.service.app.settings
            hidden = set(settings.hidden_models)
            overrides = dict(settings.model_modes)
            saved = dict(settings.saved_model_modes)
            for model_id, modes in supported.items():
                if per_mode:
                    if model_id not in overrides:
                        # An explicit [] means hidden in every mode. Keep it distinct from a missing entry.
                        overrides[model_id] = saved.pop(model_id, [] if model_id in hidden else modes)
                elif model_id in overrides:
                    saved[model_id] = overrides.pop(model_id)
                    if saved[model_id]:
                        hidden.discard(model_id)
                    else:
                        hidden.add(model_id)
            if overrides != settings.model_modes:
                self._save_preference("hidden_models", sorted(hidden), model_modes=overrides, saved_model_modes=saved)
        return {"perMode": per_mode, "count": len(supported)}

    def post(self, path: str, body: dict[str, Any]) -> Any:
        svc, app = self.service, self.service.app
        body = brand.method_ids(body)  # a page from before the rename may still send OpenFill's Automatic ids
        if path == "/api/cloud":
            return self.cloud(body)
        if path == "/api/cloud/models":
            return self.cloud_models(body)
        if path == "/api/select/preview":
            return svc.selection_preview(body.get("key"), show_mask=body.get("showMask") is True)
        if path == "/api/generate/size":
            from . import generate_size
            return generate_size.preview(svc, body)
        if path == "/api/edit/drawn":  # the Edit card's line before a run that will come out soft
            from . import sharpness
            return sharpness.preview(svc, body)
        if path == "/api/removal-advice":
            available = body.get("available")
            if (
                not isinstance(available, list)
                or len(available) > 512
                or not all(isinstance(i, str) for i in available)
            ):
                raise ValueError("Expected a list of available removal model IDs.")
            return svc.removal_advice(available)
        if path in ("/api/select", "/api/fill", "/api/expand", "/api/txt2img", "/api/generate"):
            svc.start(path.rsplit("/", 1)[1], body)
            return {"started": True}
        if path == "/api/show":
            if self.on_show:
                self.on_show(str(body.get("action") or "panel"))
            return {"ok": True}
        if path == "/api/open":
            return svc.bridge.open_file(str(body["path"]))
        if path == "/api/cancel":
            svc.cancel()
            return {"ok": True}
        if path == "/api/held":  # the answer to finished results waiting for the artist (Service.decide)
            svc.decide(str(body.get("choice", "")))
            return {"ok": True}
        if path == "/api/variation":
            svc.show_variation(int(body.get("index", 0)))
            return {"ok": True}
        if path == "/api/keep":
            note = svc.keep(str(body.get("which", "selected")))
            return {"ok": True, "note": note if isinstance(note, str) else ""}
        if path == "/api/models/download":
            return {"tasks": self._for_a_model(svc.download, str(body["id"]))}
        if path == "/api/models/activate":
            target = svc.app_for(body.get("mode", "edit")) if hasattr(svc, "routes") else app
            if "source" in body and body["source"] != (
                target.settings.fibo_source if target.settings.remote_fibo else ""
            ):
                raise ValueError("The engine changed. Choose the model again.")
            entry = target.set_active(str(body["id"]))
            return {"active": entry.id}
        if path == "/api/models/visibility-all":
            return self._all_model_scopes(body)
        if path == "/api/models/visibility":
            model_id, visible = body.get("id"), body.get("visible")
            if not isinstance(model_id, str) or not 0 < len(model_id) <= 256:
                raise ValueError("Provide a valid model ID.")
            per_mode = "modes" in body
            if per_mode:
                requested = normalize_model_modes({model_id: body["modes"]})
                if "visible" in body or model_id not in requested:
                    raise ValueError("Choose Generate, Edit or Remove for this model.")
            elif not isinstance(visible, bool):
                raise ValueError("Choose whether the model is visible.")
            with self._preferences_lock:
                hidden = set(app.settings.hidden_models)
                overrides = dict(app.settings.model_modes)
                if per_mode:
                    overrides.update(requested)
                else:
                    overrides.pop(model_id, None)
                    if visible:
                        hidden.discard(model_id)
                    else:
                        hidden.add(model_id)
                # A later individual choice takes precedence over the last bulk switch.
                related = {"model_modes": overrides}
                if model_id in getattr(app.settings, "saved_model_modes", {}):
                    saved = dict(app.settings.saved_model_modes)
                    del saved[model_id]
                    related["saved_model_modes"] = saved
                self._save_preference("hidden_models", sorted(hidden), **related)
            return {"id": model_id, "visible": model_id not in hidden, "visibleModes": overrides.get(model_id)}
        if path == "/api/layout":
            layout = normalize_panel_layout(body)
            with self._preferences_lock:
                self._save_preference("panel_layout", layout)
            return layout
        if path == "/api/options":
            return self.set_options(body)
        if path == "/api/references" or path.startswith("/api/references/"):
            mode = body.get("mode", "fill")
            if mode not in ("fill", "edit", generate.KIND):
                raise ValueError("Choose Edit or Generate for reference images.")
            refs = svc.generate_references if mode == generate.KIND else svc.references
        if path == "/api/references/clear":
            return refs.clear()
        if path == "/api/references":
            name, data = body.get("name"), body.get("data")
            if not isinstance(name, str) or not isinstance(data, str) or len(data) > 4 * ((MAX_UPLOAD + 2) // 3):
                raise ValueError("Choose a PNG, JPEG or WebP image of up to 16 MB.")
            try:
                decoded = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("The reference image could not be decoded.") from exc
            return refs.add(name, decoded)
        if path == "/api/references/remove":
            return refs.remove(body.get("id"))
        if path == "/api/references/order":
            return refs.order(body.get("ids"))
        if path == "/api/models/remove":
            named = body.get("files")
            return {"task": self._for_a_model(svc.uninstall, str(body["id"]), named if isinstance(named, dict) else None)}
        if path == "/api/models/stop":
            return {"stopped": svc.stop_download(str(body["id"]))}
        if path == "/api/models/nodes":
            return {"task": self._for_a_model(app.queue_node_install, str(body["id"]))}
        if path == "/api/models/token":
            if body.get("forget") is True:
                app.forget_token()
            elif "token" in body:
                app.save_token(str(body.get("token", "")))
            return self.token_status()
        if path == "/api/settings":
            # Validate before changing settings so a rejected amount cannot
            # partially save the toggle or other form values.
            if "fibo_boundary_match" in body and not isinstance(body["fibo_boundary_match"], bool):
                raise ValueError("Boundary color matching must be on or off.")
            values = {key: kind(body[key]) for key, kind in EDITABLE.items() if key in body}
            values = validate_fibo_settings(values)
            if "auto_feather_percent" in values:
                amount = values["auto_feather_percent"]
                if not math.isfinite(amount):
                    raise ValueError("Auto-feather area must be a finite percentage.")
                values["auto_feather_percent"] = max(0.0, min(100.0, amount))
            with self._preferences_lock:
                for key, value in values.items():
                    setattr(app.settings, key, value)
                if app.settings.remote_fibo:
                    app.settings.autostart = False
                app.settings.save(app.paths.config)
                app.reload_settings()
            if "comfy_dir" in values:
                svc.rescan_models()  # the person's own model files in that folder
            return self.settings()
        if path == "/api/comfy/setup":
            svc.setup_comfy(str(body.get("action") or "start"), str(body.get("part") or ""))
            return {"ok": True}
        if path == "/api/backend/check":
            health = svc.check_backend(body["mode"]) if "mode" in body else svc.check_backend()
            return {"ok": health.ok, "detail": health.detail, "device": getattr(health, "device", "")}
        if path == "/api/servers/add":
            return svc.add_server(body.get("name", ""), body.get("address", ""))
        if path == "/api/servers/find":
            return {"servers": svc.find_servers()}
        if path == "/api/backend/source":
            return svc.select_source(str(body["source"]))
        if path == "/api/backend/routing":
            return svc.configure_engines(body.get("enabled"), body.get("routes"))
        if path == "/api/backend/stop":
            return {"message": svc.stop_engine()}
        if path == "/api/logs":
            app.open_log_folder()
            return {"ok": True}
        if path == "/api/update":
            return self.update(body)
        if path == "/api/pictures/delete":
            return svc.delete_old_pictures()
        raise KeyError(path)


def _comfy_set(app) -> bool:
    """A ComfyUI folder Roodini can use (models and nodes live there), not just a server answering."""
    from roodini.config import comfy_layout

    return app.comfy_ready() if app.settings.remote_fibo else comfy_layout(app.settings.comfy_dir) is not None


def _comfy_problem(app) -> str:
    from roodini.config import comfy_problem

    if app.settings.remote_fibo:
        return app.remote_models.error or f"Start ComfyUI on {app.source_label()}, then press Check."
    return comfy_problem(app.settings.comfy_dir) or "ComfyUI is not set up."


def header_key_ok(headers, key: str) -> bool:
    """Whether a request's header carries the page's key: Roodini's X-Roodini-Key, or OpenFill's X-OpenFill-Key from a
    launcher of 0.48 handing files over. Neither, or the two with different values, is refused."""
    given = [value for value in (headers.get(brand.KEY_HEADER), headers.get(brand.LEGACY_KEY_HEADER)) if value]
    if not given or any(value != given[0] for value in given[1:]):
        return False
    return secrets.compare_digest(given[0], key)


def make_handler(api: Api) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = brand.SERVER_NAME

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
            pass

        def _authorised(self) -> bool:
            query = parse_qs(urlparse(self.path).query)
            if secrets.compare_digest((query.get("key") or [""])[0], api.key):
                return True
            return header_key_ok(self.headers, api.key)

        def _send(self, code: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data: Any) -> None:
            self._send(code, json.dumps(data, default=str).encode("utf-8"))

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if not self._authorised():
                self._send(403, b"Open Roodini from its launcher (the address carries a key).", "text/plain")
                return
            try:
                if path in ("/", "/index.html"):
                    # Inline both icons so the browser never needs a second authenticated URL.
                    page = (STATIC / "index.html").read_bytes()
                    icon = base64.b64encode((STATIC / "joey.png").read_bytes())
                    page = page.replace(b"__INSTALL_GUIDE__", brand.install_guide().encode("ascii"))
                    self._send(200, page.replace(b"__JOEY_PNG__", icon), "text/html; charset=utf-8")
                elif path == "/help":  # the guide of this version (bar.Bar.open_guide)
                    size = (parse_qs(urlparse(self.path).query).get("size") or [""])[0]
                    self._send(200, guide.page(min(300, int(size)) if size.isdecimal() and len(size) == 3 else 100), "text/html; charset=utf-8")
                elif path == "/api/ping":
                    closing = getattr(api, "closing", None)
                    self._json(200, {"ok": True, "version": __version__, "closing": bool(closing and closing())})
                elif path == "/api/state":
                    modes = parse_qs(urlparse(self.path).query).get("mode")
                    self._json(200, api.state(modes[0]) if modes else api.state())
                elif path == "/api/models":
                    modes = parse_qs(urlparse(self.path).query).get("mode")
                    data = api.models(modes[0]) if modes else api.models()
                    rows = data.get("rows") or []
                    self._json(200, data | {"tips": tips.model_tips(rows), "generateTips": tips.generate_tips(rows)})
                elif path == "/api/tips":
                    self._json(200, tips.page(service=api.service))
                elif path == "/api/sources":
                    self._json(200, api.sources())
                elif path == "/api/pictures":
                    self._json(200, api.pictures())
                elif path == "/api/cloud":
                    self._json(200, api.cloud())
                elif path == "/api/models/uninstall":
                    self._json(200, api.uninstall_plan((parse_qs(urlparse(self.path).query).get("id") or [""])[0]))
                elif path == "/api/models/token":
                    self._json(200, api.token_status())
                elif path == "/api/cloud/models":
                    self._json(200, api.cloud_models())
                elif path == "/api/settings":
                    self._json(200, api.settings())
                elif path == "/api/layout":
                    self._json(200, api.layout())
                elif path == "/api/references":
                    modes = parse_qs(urlparse(self.path).query).get("mode")
                    self._json(200, api.service.reference_rows(modes[0]) if modes else api.service.reference_rows())
                elif path == "/api/comfy/preflight":  # what "Set it up" would load (read-only)
                    self._json(200, api.service.comfy_preflight())
                elif path == "/api/thumb":
                    data = api.thumbnail(int((parse_qs(urlparse(self.path).query).get("i") or ["0"])[0]))
                    if data:
                        self._send(200, data, "image/jpeg")
                    else:
                        self._send(204, b"", "text/plain")
                elif path == "/api/preview":
                    st = api.service.state
                    with st.lock:
                        data, mime = st.preview, st.preview_mime or "image/jpeg"
                    if not data:
                        self._send(204, b"", "text/plain")
                    else:
                        self._send(200, data, mime)
                else:
                    self._send(404, b"not found", "text/plain")
            except Exception as err:  # noqa: BLE001
                self._json(500, {"error": _said(err)})

        def do_POST(self) -> None:  # noqa: N802
            if not self._authorised():
                # Read a small body before refusing: answering first makes Windows abort the connection while the
                # client is still sending, so it never sees the 403.
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if 0 < length <= 65536:
                    self.rfile.read(length)
                self.close_connection = True
                self._send(403, b"forbidden", "text/plain")
                return
            try:
                path = urlparse(self.path).path
                length = int(self.headers.get("Content-Length") or 0)
                limit = 4 * ((MAX_UPLOAD + 2) // 3) + 4096 if path == "/api/references" else 1_000_000
                if not 0 <= length <= limit:
                    self.close_connection = True
                    self._json(413, {"error": "The request is too large."})
                    return
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
                self._json(200, api.post(path, body))
            except KeyError as err:
                self._json(404, {"error": f"unknown request {err}"})
            except Exception as err:  # noqa: BLE001
                self._json(400, {"error": _said(err) if isinstance(err, BackendError) or not isinstance(err, RuntimeError)
                                 else str(err)})

    return Handler


class _LoopbackHTTPServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer resolves the host name. The local panel only uses its numeric address.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def serve(api: Api, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Start the page on 127.0.0.1 in a background thread; returns (server, url with key)."""
    server = _LoopbackHTTPServer(("127.0.0.1", port), make_handler(api))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="roodini-web", daemon=True).start()
    host, real_port = server.server_address[:2]
    return server, f"http://{host}:{real_port}/?key={api.key}"
