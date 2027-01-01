# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Canvas desktop controller for Roodini.

The withdrawn Tk root owns the shared model, settings and job controls. The movable
Canvas surfaces and Joey are the only desktop views. Background work posts to the
Tk thread through call_soon.
"""

from __future__ import annotations

import gc
import io
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image, ImageDraw

from roodini.catalog import LEAVES
from roodini.config import model_visible
from roodini.local_models import YOURS
from roodini.remote_models import H3_IMAGE_ID

from . import brand, canvas_cloud, edit_plan, engine_link, generate_size, layer_scope, scale, sharpness, ui
from . import generate as gen
from .cast import OPTION as CAST_OPTION
from .edit_plan import AUTO_EDIT
from .edit_plan import plan as plan_edit
from .howto import hint
from .later import Reading
from .menu import Watcher
from .modelinfo import choose_card_line, hardware_line, tell_states
from .removal_advice import AUTO, SCENE_PLACEHOLDER, removal_scenes, selection_hint
from .scale import px
from .selection_advice import all_selected, area_label
from .service import REMOVE_SELECTION, TEXTURE_LABEL, TEXTURE_REMOVAL, Service
from .tips import CONTROLS, TOGGLE_KEYS
from .ui import ACCENT, BAD, BG, CW, DIM, LABEL_W, LINE, OK, PAD, PANEL, TEXT, WARN, W, photo

if TYPE_CHECKING:
    from .web import Api

WIDTH = W
PREVIEW_MAX = (CW - 24, 230)
THUMB_H = 72
THUMB_COLUMNS = 5

TABS = ((gen.KIND, gen.TITLE), ("select", "Select"), ("fill", "Edit"), ("remove", "Remove"))
EDIT_TOOLS = (("fill", "Fill"), ("expand", "Expand"), ("txt2img", "Create"))
STARTER = ("lama-big", "dreamshaper-8-inpainting")
FOOTER_H = 65  # the action bar: divider, 12 px, a 36 px button, 16 px
GO = {
    gen.KIND: gen.TITLE,
    "select": "Select by description",
    "fill": "Generate",
    "remove": "Remove",
    "expand": "Expand",
    "txt2img": "Create",
}
PLACEHOLDERS = {
    gen.KIND: "Describe the picture you want.",
    "fill": "Describe what to add, or leave it empty to fill from the surroundings.",
    "expand": "Optional: describe what the new area shows.",
    "txt2img": "Describe the image you want.",
}
TOUCHPAD = ("TouchpadScroll", "39")  # the type of that event, by its name or as Tkinter tells one it does not know
TURN = 40  # design pixels that two fingers move for one turn of a wheel
SAVE_LASTS = 120.0  # seconds a save may still take when PhotoCraft is closed: 24 megapixels as PNG need two to four on a fast computer
NO_SELECTION = "Select an area first: Marquee, Lasso or Object Selection."
SETUP_TIPS = {  # the setup card's buttons, by label
    "Choose folder": CONTROLS["setup.folder"],
    "How to install": CONTROLS["setup.help"],
    "Open model manager": CONTROLS["setup.models"],
}
NO_MODELS = "No models installed"
# Marks of the context line that only say what it is about; they draw no icon (a square there read as a checkbox).
NEUTRAL_MARKS = ("selection", "image")


def icon_image(size: int = 64) -> Image.Image:
    """Use the same Joey artwork as the Canvas toolbar."""
    return ui.app_icon_image(size)


def short_name(name: str) -> str:
    """A model's name without its parenthesised details. A file of the artist's own has the name it has (names.plain)."""
    if name.endswith(YOURS):
        return name.rpartition(" (")[0] or name
    return name.split(" (")[0].strip() or name


# Prefer a dedicated eraser when selecting the managed default.
PROMPT_FREE = ("lama-big", "mat-places512")


def removal_choices(facts: dict[str, Any], *, existing_server: bool = False) -> dict[str, str]:
    """Remove object's model menu: label -> Service removal value, default first.

    With LaMa (or MAT) installed the default is LaMa at the image's own resolution
    ("default"); then every other installed model that can remove, used as picked: MAT,
    the erasers, and each generation model (with a background-only prompt)."""
    models = facts.get("models") or {}
    removers = list(models.get("remove", []))
    if existing_server:
        # H3 last: it builds the place from pieces of the rest of the picture, which is right on a lawn and puts a
        # second head into a crowd.
        choices = {TEXTURE_LABEL: TEXTURE_REMOVAL}
        for last in (False, True):
            choices.update({name: model_id for model_id, name in removers if (model_id == H3_IMAGE_ID) == last})
        return choices
    ids = {model_id for model_id, _name in removers}
    painters = [(i, n) for i, n in models.get("fill", []) if i not in ids]
    active = facts.get("active") or ""
    painters.sort(key=lambda m: m[0] != active)
    out: dict[str, str] = {}
    default = next((m for m in PROMPT_FREE if m in ids), "")
    if default:
        name = next(n for i, n in removers if i == default)
        out[f"{short_name(name)} (default)"] = "default"
    for model_id, name in removers + painters:
        if model_id == default:
            continue
        label = name if name.endswith(YOURS) else short_name(name)  # whole: by its end names.plain knows whose it is
        while label in out:
            label += " "
        out[label] = model_id
    texture = {TEXTURE_LABEL: TEXTURE_REMOVAL}
    return {**out, **texture} if default else {**texture, **out}


def fill_choices(facts: dict[str, Any]) -> dict[str, str]:
    """Edit's model menu: every installed model that can paint. Those that only remove (LaMa, MAT, RORem) are Remove's:
    they ignore what is written, and somebody who asked for a white background got their mug taken out."""
    return {name: model_id for model_id, name in (facts.get("models") or {}).get("fill", [])}


def expand_margins(width: int, height: int, preset: tuple[int, int] | None) -> tuple[int, int, int, int]:
    """(left, top, right, bottom) pixels that bring the canvas to ``preset``'s aspect ratio,
    split evenly; ``None`` adds 25% on every side."""
    if preset is None:
        x, y = round(width * 0.25), round(height * 0.25)
        return x, y, x, y
    rw, rh = preset
    w, h = width, height
    if width * rh < height * rw:
        w = round(height * rw / rh)
    else:
        h = round(width * rh / rw)
    dx, dy = w - width, h - height
    return dx // 2, dy // 2, dx - dx // 2, dy - dy // 2


class Refresher:
    """Slow facts for the panel, looked up off the UI thread every few seconds."""

    CACHED = ("comfy_ok", "models", "active", "active_name", "rows", "hardware", "gpu_vendor", "source")

    def __init__(self, service: Service, cache: Path | None = None) -> None:
        self.service = service
        self.mode = "edit"
        self.inventories = {}
        self.cache = cache
        initial = service.app_for("edit")
        source = initial.settings.fibo_source if initial.settings.remote_fibo else ""
        self.facts: dict[str, Any] = self._load_cache(source)
        if initial.settings.remote_fibo:
            self.facts.update(hardware=f"{initial.source_label()} · ComfyUI", gpu_vendor="")
        self._hardware: str | None = self.facts.get("hardware") or None
        self._vendor: str | None = self.facts.get("gpu_vendor") or None  # nvidia, amd, intel, apple, none
        self._saved = ""
        self.hw = None  # roodini.hardware.Hardware once detected (look), for the models suggested at a first start
        self._hw_tried = False  # hardware.detect ran in this run (look), also when the cache had the hardware line
        self._tried: set[str] = set()  # computers whose tunnel this toolbar opened once (_first_connection)
        self._down: dict[str, bool] = {}  # whether each computer did not answer at its last look
        self._lost: dict[str, tuple[int, float]] = {}  # address of a lost tunnel -> (tries, when the next is due)
        self.lock = threading.Lock()
        self.wake = threading.Event()
        service.parts_came = self.wake.set  # a part of the setup has arrived: the lists show it at once
        threading.Thread(target=self._loop, name="roodini-bar-refresh", daemon=True).start()

    def _load_cache(self, source: str | None = None) -> dict[str, Any]:
        """The facts of the last run, so Models and the model list show at once; the first
        look replaces them a moment later."""
        if self.cache is None:
            return {}
        try:
            data = json.loads(self.cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or not data.get("comfy_ok"):
            return {}
        if source is not None and data.get("source") != source:
            return {}
        data["models"] = {k: [tuple(m) for m in v] for k, v in (data.get("models") or {}).items()}
        for row in data.get("rows") or []:
            if str(row.get("statusText", "")).startswith(
                ("Downloading", "Waiting", "Removing", "Installing", "Working", LEAVES)
            ):
                row["statusText"] = ""
        data["cached"] = True
        return data

    def _save_cache(self, facts: dict[str, Any]) -> None:
        if self.cache is None or not facts.get("rows"):
            return
        text = json.dumps({k: facts.get(k) for k in self.CACHED})
        if text != self._saved:
            try:
                self.cache.write_text(text, encoding="utf-8")
                self._saved = text
            except OSError:
                pass

    def get(self) -> dict[str, Any]:
        with self.lock:
            app = self.service.app_for(self.mode)
            key = (self.mode, app.settings.fibo_source if app.settings.remote_fibo else "")
            if key in self.inventories:
                return dict(self.inventories[key])
            if self.mode == "select":
                facts = {"comfy_ok": True, "source": key[1], "models": {}, "rows": [], "hardware": "WeVisOne-VL"}
                if (app is self.service.app and not app.settings.remote_fibo
                        and self.facts.get("source", "") == key[1]):
                    # Before Select's first look: what the other tools found of Roodini's own engine (live, round 4
                    # follow-up: the bar said "ready" for a second, then "not running"), or that nobody looked yet.
                    if not self.facts:
                        return {}
                    facts.update(self._of_engine(self.facts))
                return facts
            if self.facts.get("source", "") != key[1]:
                return {
                    "comfy_ok": app.settings.remote_fibo,
                    "source": key[1],
                    "models": {},
                    "rows": [],
                    "hardware": f"{app.source_label()} · ComfyUI" if app.settings.remote_fibo else "",
                }
            return dict(self.facts)

    def _loop(self) -> None:
        from . import comfy_connection

        comfy_connection.on_attempt_end(lambda _url: self.wake.set())  # a connection attempt ended: look again at once
        while True:
            mode = self.mode
            app = self.service.app_for(mode)
            source = app.settings.fibo_source if app.settings.remote_fibo else ""
            answered = self._look_around(app)
            if answered is None:
                self.wake.wait(1.0)  # its tunnel is being opened: no look says anything before that ends
                self.wake.clear()
                continue
            try:
                if mode == "select":
                    facts = self.select_look(app)
                elif answered:
                    facts = self.look(app)
                else:
                    link = engine_link.for_app(app)
                    why = link.sentence(engine_link.NOT_ANSWERING) if link is not None else "Not answering."
                    facts = self._kept(mode, source, {"error": why, "comfy_ok": False, "comfy_problem": why,
                                                      "remote": True})
            except Exception as err:  # noqa: BLE001 - shown on the panel
                facts = {"error": str(err)}
                if app.settings.remote_fibo:
                    facts.update(comfy_ok=False, comfy_problem=str(err), remote=True)
                    facts = self._kept(mode, source, facts)
            if app is not self.service.app_for(mode) or source != (
                app.settings.fibo_source if app.settings.remote_fibo else ""
            ):
                continue  # a reply from the former source cannot repaint the new source's UI
            self._store(mode, source, facts)
            self.wake.wait(4.0)
            self.wake.clear()

    def _store(self, mode: str, source: str, facts: dict[str, Any]) -> None:
        """Keep one look's facts: the tool's own, and (not Select's) the last facts that stand in for a tool not looked
        at yet (get). Select's facts hold only its own model rows: standing in for Remove or Edit after a switch, they
        said "no model" and opened the setup card on a computer with models (live, round 4 follow-up)."""
        facts["source"] = source
        with self.lock:
            if mode != "select":
                self.facts = facts
            self.inventories[mode, source] = facts
        if mode != "select" and not (facts.get("error") or facts.get("stale")):
            self._save_cache(facts)  # only what was read from the computer just now; Select's are only its own

    def select_look(self, app) -> dict[str, Any]:
        """Select's facts. Select has no model list on the bars, so no models; on Roodini's own engine the rows of the
        models Select can use (capability "select"), with the downloads under way, so Manage models offers them and
        shows how far they are. Never the other tools' rows: nothing else reads them as Select's. The setup card, which
        is about the whole engine, finds every row under "engine_rows". "select_model": whether Select's model is there
        (``_select_model``). Where Select runs on another computer nothing of this is known, and nothing is said."""
        facts: dict[str, Any] = {"comfy_ok": True, "models": {}, "rows": [], "hardware": "WeVisOne-VL"}
        if app is not self.service.app or app.settings.remote_fibo or getattr(app, "selection_helper", False):
            return facts
        try:
            found = self.look(app)
        except Exception:  # noqa: BLE001 - Select itself says what is wrong when it runs, as it always did
            return facts
        if not found.get("comfy_ok"):
            # An engine that answers at its address is enough for Select, also where Roodini knows no folder of it.
            return facts if self._running(app) else {**facts, **self._of_engine(found)}
        facts["engine_rows"] = found.get("rows") or []
        facts["rows"] = [row for row in facts["engine_rows"] if "select" in (row.get("capabilities") or ())]
        facts.update({key: found[key] for key in ("current", "pending", "download", *self.OF_THE_ENGINE) if key in found})
        facts["select_model"] = self._select_model(app, facts["rows"])
        return facts

    OF_THE_ENGINE = ("running", "startable", "resting", "asked")  # whether it runs, and what to do if not

    @staticmethod
    def _of_engine(found: dict[str, Any]) -> dict[str, Any]:
        """What a look says about Roodini's own engine itself, which is as true for Select: that none is installed, or
        whether it runs."""
        keys = ("comfy_ok", "comfy_problem", "gpu_vendor") if found.get("comfy_ok") is False else Refresher.OF_THE_ENGINE
        return {key: found[key] for key in keys if key in found}

    def _select_model(self, app, rows) -> bool | None:
        """Whether Roodini's own engine has a model Select can use: any file of ``wevisone.MODEL``, not only the two of
        the list. None where that is not certain, which nothing takes for missing: a running engine that could not say,
        one too old for Select (it needs an update, not a model), or a stopped one that may read other folders than its
        own (extra model paths, or the options of an artist who starts it by hand)."""
        from roodini.comfy_api import ComfyClient
        from roodini.config import comfy_layout

        from . import wevisone

        if any(row.get("installed") for row in rows):
            return True
        try:
            for folder in ("text_encoders", "clip"):
                for _path, _folders, names in os.walk(Path(app.models_root) / folder, followlinks=True):
                    if any(wevisone.MODEL.fullmatch(name) for name in names):
                        return True
            if self._running(app):
                try:
                    return bool(wevisone.encoder(ComfyClient(app.server.url(), timeout=3.0)))
                except wevisone.SelectModelMissing as err:
                    return False if err.need == wevisone.MODEL_FILE else None
            options = str(app.settings.extra_server_args or "")
            folder = comfy_layout(app.settings.comfy_dir)["main"].parent
            unsure = (not app.settings.autostart or "--extra-model-paths" in options or "--base-directory" in options
                      or (folder / "extra_model_paths.yaml").exists() or wevisone.too_old(folder))
            return None if unsure else False
        except Exception:  # noqa: BLE001 - not known: Select says it itself when it runs
            return None

    def _kept(self, mode: str, source: str, failure: dict[str, Any]) -> dict[str, Any]:
        """The last good facts of this tool's computer, marked stale, with why they could not be read now: its models,
        and the method picked among them, stay on the bars while the computer does not answer."""
        with self.lock:
            last = self.inventories.get((mode, source))
            if last is None and self.facts.get("source", "") == source:
                last = self.facts
        if not last or not last.get("models"):
            return failure
        kept = {k: v for k, v in last.items() if k not in ("error", "comfy_problem", "cached")}
        kept.update(failure, stale=True)
        return kept

    def _look_around(self, app) -> bool | None:
        """Look at every computer the tools use, each once and at most four at a time. True when the current tool's
        computer answered (always for Roodini's own engine, which is never looked at here), False when it did not,
        None while its tunnel is being opened. A tunnel is opened for the first connection, and again when it is gone
        (``_reopen``)."""
        from . import comfy_connection

        current = engine_link.for_app(app)
        if current is not None:
            self._first_connection(app, current)
            if comfy_connection.attempting(current.url):
                self._down[current.url] = True  # what was read of it meanwhile is not worth keeping
                return None
        links = {} if current is None else {current.url: current}
        apps = {} if current is None else {current.url: app}
        for mode in ("generate", "select", "edit", "remove"):
            try:
                other = self.service.app_for(mode)
                link = engine_link.for_app(other)
            except Exception:  # noqa: BLE001 - a tool without a computer of its own
                continue
            if link is not None and link.url not in links and self._may_probe(link):
                links[link.url], apps[link.url] = link, other
        if len(links) == 1:
            results = {url: link.probe() for url, link in links.items()}
        elif links:
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(max_workers=4, thread_name_prefix="roodini-probe") as pool:
                futures = {url: pool.submit(link.probe) for url, link in links.items()}
                results = {url: future.result() for url, future in futures.items()}
        else:
            results = {}
        for url, link in links.items():
            if results.get(url):
                self._lost.pop(url, None)
            elif link.tunnel_gone() and (link is current or link.answered):  # one that never came waits for its tool
                self._reopen(apps[url], link)
        if current is None:
            return True
        answered = results.get(current.url, False)
        if answered and self._down.get(current.url):
            try:
                app.refresh_remote_models(force=True)  # it is back: read its models now, not when the cache expires
            except Exception:  # noqa: BLE001 - the look below says what is wrong
                pass
        self._down[current.url] = not answered
        return answered

    @staticmethod
    def _may_probe(link) -> bool:
        """A computer behind a tunnel is looked at once its tunnel was opened (or tried): before that, nothing
        listens there."""
        from . import comfy_connection

        if not link.tunnelled:
            return True
        opened = comfy_connection.tunnel_alive(link.url) or comfy_connection.outcome(link.url) is not None
        return opened and not comfy_connection.attempting(link.url)

    def _first_connection(self, app, link) -> None:
        """Open the current tool's tunnel once, if nothing has tried yet: a routed computer's own first connection, or
        the shared one's when the start-up connection did not run (for example after its settings were reloaded).
        Beside the looks: one that is not there takes up to 15 s, and the artist may have gone on to another tool."""
        from . import comfy_connection

        if (not link.tunnelled or link.url in self._tried or comfy_connection.attempting(link.url)
                or comfy_connection.outcome(link.url) is not None):
            return
        self._tried.add(link.url)
        comfy_connection.beside(link.url, getattr(app, "first_connection", None) or app.server.ensure_running)

    # Seconds from one try to open a lost tunnel to the next; the last goes on for as long as it is gone.
    REOPEN = (0.0, 15.0, 30.0, 60.0)

    def _reopen(self, app, link) -> None:
        """Open a tunnel again that is gone: the PhotoCraft that had opened it for all of them was closed, or the
        network or the computer went away for a while. A job that waits then gets its result (``wait_for``)."""
        from . import comfy_connection

        found, now = comfy_connection.outcome(link.url) or {}, time.monotonic()
        if comfy_connection.attempting(link.url) or found.get("cause") == "no-login":
            return  # one that does not let this computer in will not next time either: Try again and Check still ask
        tries, due = self._lost.get(link.url, (0, 0.0))
        if not tries and found.get("ok") is False and link.answered < found["started"]:
            tries, due = 1, found["ended"] + self.REOPEN[1]  # the first connection, or a check, has just tried it
        if now >= due:
            tries, due = tries + 1, now + self.REOPEN[min(tries + 1, len(self.REOPEN) - 1)]
            comfy_connection.beside(link.url, app.server.ensure_running)
        self._lost[link.url] = tries, due

    def look(self, app=None) -> dict[str, Any]:
        from roodini import catalog as cat
        from roodini.config import comfy_layout, comfy_problem

        app, asked = app or self.service.app_for(self.mode), time.monotonic()
        comfy_ok = app.settings.remote_fibo or comfy_layout(app.settings.comfy_dir) is not None
        facts: dict[str, Any] = {
            "comfy_ok": comfy_ok,
            "comfy_problem": "" if comfy_ok else comfy_problem(app.settings.comfy_dir),
        }
        if not comfy_ok:
            facts["gpu_vendor"] = self._gpu_vendor()
            return facts
        rows = app.model_rows(None)
        status = app.task_status()
        current = status.get("current") or {}
        pending = tell_states(app, rows, status)
        models: dict[str, list[tuple[str, str]]] = {}
        for row in rows:
            if row["installed"] and row["runnable"] and not row["missing_models"] and not row["missing_nodes"]:
                for capability in row["capabilities"]:
                    label = row.get("removal_label") if capability == "remove" else None
                    models.setdefault(capability, []).append((row["id"], label or row["name"]))
        active = app.active_model_id()
        facts.update(
            models=models,
            active=active,
            active_name=next((r["name"] for r in rows if r["id"] == active), ""),
            downloading="",
            current=current,
            pending=pending,
        )
        busy = [r for r in rows if r["id"] == current.get("model_id") or r["id"] in pending]
        if busy:
            facts["downloading"] = "; ".join(f"{r['name']}: {r['statusText']}" for r in busy)
        names = {r["id"]: r["name"] for r in rows}
        if current.get("type") == "download" and current.get("model_id") in names:
            total = current.get("total") or 0
            facts["download"] = {
                "id": current["model_id"],
                "name": names[current["model_id"]],
                "fraction": (current.get("done") or 0) / total if total else 0.0,
            }
        else:
            waiting = [
                t for t in app.server.pending_tasks() if t.get("type") == "download" and t.get("model_id") in names
            ]
            if waiting:
                facts["download"] = {
                    "id": waiting[0]["model_id"],
                    "name": names[waiting[0]["model_id"]],
                    "fraction": 0.0,
                }
        facts["starter_missing"] = [r["id"] for r in rows if r["id"] in STARTER and not r["installed"]]
        facts["rows"] = rows
        if (not app.settings.remote_fibo and getattr(app.settings, "autostart", True) is False
                and getattr(app.server, "asked", False) is not True):
            # Nothing starts this computer's engine for a job (Start the AI engine with PhotoCraft is off): whether it
            # runs now, so the Computer bar never says "ready" for one that is stopped (engine_link._own).
            facts.update(running=self._running(app), startable=engine_link.startable(app), asked=asked)
        elif not app.settings.remote_fibo:
            facts.update(resting=self._rests(app), asked=asked)
        if app.settings.remote_fibo:
            self._hardware, self._vendor = f"{app.source_label()} · ComfyUI", ""
        elif self._hardware is None or self._vendor is None or not getattr(self, "_hw_tried", False):
            # Detected once per run even when the last run's facts (bar-models.json) already name the hardware: the
            # suggested models and Select's model size need the graphics card itself (self.hw), not its line.
            self._hw_tried = True
            try:
                from roodini import hardware

                hw = hardware.detect(app.models_root, app.server.url())
                self._hardware, self._vendor = hardware_line(hw), hw.gpu_vendor
                self.hw = self.service.hardware = hw  # which models suit this computer (canvas_start.select_choice)
            except Exception:  # noqa: BLE001 - only shown in the Models view
                self._hardware, self._vendor = "", ""
        facts["hardware"] = self._hardware
        facts["gpu_vendor"] = self._vendor
        if self._vendor == "amd":
            cat.add_amd_notes(rows, app.catalog)  # what may not work on an AMD card
        return facts

    @staticmethod
    def _running(app) -> bool:
        """Whether Roodini's own ComfyUI answers now (a closed port answers at once). Never raises."""
        try:
            return bool(app.server.is_healthy())
        except Exception:  # noqa: BLE001 - not answering is what the bar says
            return False

    @staticmethod
    def _rests(app) -> bool:
        """Roodini's own ComfyUI does not run now, and starts by itself when a tool needs it: stopped when idle, or by hand. Its
        port is asked only where nobody looks after one that runs, and a closed port answers at once. Never raises."""
        from roodini.comfy_api import ComfyClient

        try:
            return not app.server.read_state() and not ComfyClient(app.server.url(), timeout=1.0)._loopback_port_open()
        except Exception:  # noqa: BLE001 - not known, so nothing is said about it
            return False

    def _gpu_vendor(self) -> str:
        """Who made the graphics card (``Hardware.gpu_vendor``), detected once."""
        if self.service.app.settings.remote_fibo:
            return ""
        if self._vendor is None:
            try:
                from roodini import hardware

                self._vendor = hardware.detect(None, None).gpu_vendor
            except Exception:  # noqa: BLE001 - only changes a few words of the setup card
                self._vendor = ""
        return self._vendor


def cover(image: Image.Image, width: int, height: int, radius: int = 0, bg: str = PANEL) -> Image.Image:
    """``image`` scaled to cover ``width`` x ``height`` (cropped in the middle), corners rounded on ``bg``."""
    im = image.convert("RGB")
    scale = max(width / im.width, height / im.height)
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    im = im.resize((w, h), Image.LANCZOS)
    left, top = (w - width) // 2, (h - height) // 2
    im = im.crop((left, top, left + width, top + height))
    return rounded(im, radius, bg) if radius else im


def rounded(im: Image.Image, radius: int, bg: str) -> Image.Image:
    mask = Image.new("L", (im.width * 4, im.height * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width * 4 - 1, im.height * 4 - 1), radius=radius * 4, fill=255)
    mask = mask.resize(im.size, Image.BOX)
    base = Image.new("RGB", im.size, bg)
    base.paste(im, (0, 0), mask)
    return base


def swept(delta: int) -> int:
    """How far two fingers moved, in pixels, up counted positive: the lower half of a <TouchpadScroll>'s number."""
    low = delta & 0xFFFF
    return low - 0x10000 if low >= 0x8000 else low


class Bar:
    """The window. ``show(action)`` is what the Filter > Plug-ins entry calls."""

    def __init__(
        self, service: Service, watcher: Watcher, page_url: str, profile: Path, *,
        api: Api | None = None, editor_pid: int | None = None,
    ) -> None:
        from .web import Api

        self.service, self.watcher, self.page_url, self.profile = service, watcher, page_url, profile
        self.api = Api(service) if api is None else api
        self.settings_file = profile / "bar.json"
        self.prefs = self._load_prefs()
        for retired in ("canvasEnabled", "canvasFolded", "collapsed", "pill_off", "told_reopen"):
            self.prefs.pop(retired, None)
        self.calls: queue.Queue = queue.Queue()  # actions from other threads
        self.refresher = Refresher(service, profile / "bar-models.json")
        service.on_engine = self.refresher.wake.set  # the engine runs now, or does not: the bars say so at once
        self.wrap = CW
        self.colors = {"BG": BG, "OK": OK, "BAD": BAD, "DIM": DIM, "TEXT": TEXT, "WARN": WARN}
        # The screen's real pixels before the first window (Windows), so Roodini's letters are as sharp as
        # PhotoCraft's; every size then follows the screen's scale or the Interface size setting (scale.setup).
        scale.screen_aware()
        self.root = tk.Tk(className=brand.NAME)
        self.root.withdraw()  # Shared controls live here. Only Canvas toplevels are ever mapped.
        self.root.title("Roodini")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.hide)
        scale.setup(self.root, self.prefs)
        self.fonts = ui.fonts(self.root)
        ui.set_hints(self.root, self.prefs.get("hints"))
        self.small = self.fonts.small
        self.bold = self.fonts.bold
        try:
            self._icon = photo(icon_image())
            self.root.iconphoto(True, self._icon)
        except Exception:  # noqa: BLE001 - the window works without an icon
            pass
        from .tether import Tether

        self.tether = Tether()
        self.tether.editor_pid = editor_pid
        self._mac_shortcut = None
        self._aqua_toggle = None
        self.tab = tk.StringVar(value="fill")
        self.variations = tk.IntVar(value=max(1, min(5, int(self.prefs.get("variations", 1)))))
        # Whether somebody has pressed a number. A 1 was stored for everybody up to 0.56, also for whoever never did.
        self.count_chosen = self.variations.get() > 1 or self.prefs.get("variationsChosen") is True
        self.model_choice = tk.StringVar(value="")
        self.target = tk.StringVar(value="image")
        self.size_name = tk.StringVar(value="1:1")
        self.megapixels = tk.StringVar(value="1")
        self._preview_seq = -1
        self._images: list[Any] = []  # keep PhotoImages alive
        self._thumbs_for: tuple = ()
        self._model_ids: dict[str, str] = {}
        self._cloud_picks: dict[str, str] = {}  # Explicit, per-tool choices for this session only.
        self._model_tool = ""  # the tool (canvas_cloud.task) whose model ``model_choice`` is
        # What is chosen for a tool but missing from its list now, and what stands there meanwhile (canvas_cloud.extend).
        self._gave_way: dict[str, tuple[str, str]] = {}
        self._last_state = ""
        self._note: tuple[str, str, str] | None = None  # (text, colour, the context it replaced)
        self._shown: dict[str, Any] = {}  # what each part last showed, so a tick changes only what changed
        self._help_topic, self._help_shows = "", False  # the last hint's section of the guide, and whether it shows
        self._in_front = False  # PhotoCraft or Roodini, at the last tick (_mind_the_front)
        self._saves_at_the_end, self._save_until, self.not_saved = [], 0.0, ""  # _a_save_goes_on
        self.root._roodini_help = self._help_key
        self.root.bind_all("<F1>", self._help_here, add="+")
        for used in ("<KeyPress>", "<ButtonPress>"):
            self.root.bind_all(used, self._hands_on, add="+")
        self._build()
        self._place()
        if not self.tether.available and self.root.tk.call("tk", "windowingsystem") == "aqua":
            from .mac_shortcut import AquaToggle

            self._aqua_toggle = AquaToggle(self.root)
        elif not self.tether.available:
            self.root.bind_all("<Control-Alt-o>", self._local_toggle, add="+")
            self.root.bind_all("<KeyRelease-o>", self._local_release, add="+")
            self.root.bind_all("<FocusOut>", self._local_release, add="+")
        self.root.after(150, self._tick)
        self.root.after(30, self._drain)

    # setup ------------------------------------------------------------------------

    def _hands_on(self, event: Any) -> None:
        """Somebody types or presses something on Roodini's windows: no test of a tool begins now (try_out). On the setup's own card
        it may be the test that was asked for."""
        guide = getattr(getattr(self, "canvas_bars", None), "guide", None)
        if guide is None or not f"{event.widget}.".startswith(f"{guide.window}."):
            self.service.hands_on = time.monotonic()

    def _load_prefs(self) -> dict[str, Any]:
        try:
            prefs = json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return brand.method_ids(prefs)  # a model chosen as OpenFill's Automatic is Roodini's Automatic

    def _save_prefs(self) -> None:
        try:
            self.settings_file.write_text(json.dumps(self.prefs), encoding="utf-8")
        except OSError:
            pass

    def _build(self) -> None:
        from .panels import ReferenceView, SectionStack, SettingsViews

        root, f = self.root, self.fonts
        # The unmapped controls still share the model, selection, settings and job state with Canvas.
        self.footer = ui.frame(root)
        self.footer.pack(side="bottom", fill="x")
        self.scroller = tk.Canvas(root, width=W, height=10, bg=BG, bd=0, highlightthickness=0, yscrollincrement=1)
        self.scroller.pack(fill="both", expand=True)
        self.inner = ui.frame(self.scroller)
        self._inner_item = self.scroller.create_window(0, 0, window=self.inner, anchor="nw", width=W)
        self.inner.bind("<Configure>", lambda _e: self._inner_changed())
        root.bind_all("<MouseWheel>", self._wheel, add="+")
        root.bind_all("<Button-4>", self._wheel, add="+")
        root.bind_all("<Button-5>", self._wheel, add="+")
        self._swept = 0
        try:  # Tk 9: precise touchpad scrolling
            root.bind_all("<TouchpadScroll>", self._wheel, add="+")
        except tk.TclError:
            pass
        self._resize_soon = False
        self.sections = SectionStack(
            self.inner,
            self.scroller,
            self.service.app.settings.panel_layout,
            lambda layout: self.api.post("/api/layout", layout),
            lambda message: ui.message(self.root, message),
        )
        self.sections.pack(fill="x", padx=PAD)
        self.main = self.sections.bodies["edit"]
        self.bottom_gap = ui.gap(self.inner, 16)
        self.bottom_gap.pack(fill="x")

        m = self.main
        self.modes = ui.Seg(m, TABS, self.select_tab, CW, 13)
        self.tab_buttons = {key: _SegKey(self.modes, key) for key, _label in TABS}
        self.edit_tools = ui.Seg(m, EDIT_TOOLS, self.select_tab, CW, 12)
        from .select_view import SelectView

        self.select_view_panel = SelectView(self, m)
        self.context_row = ui.frame(m)
        self.context_icon = tk.Label(self.context_row, bg=BG, bd=0, highlightthickness=0)
        self.context_icon.pack(side="left", anchor="n", pady=(1, 0))
        self.context = ui.small(self.context_row, "", wrap=CW - 20)
        self.context.pack(side="left", padx=(6, 0), fill="x")
        self.remove_scene_row = ui.frame(m)
        removal_label = "Kind of removal"
        label_width = max(LABEL_W, self.fonts.small.measure(removal_label) + 2)
        self.remove_scene_box = ui.Select(
            self._row(self.remove_scene_row, removal_label, label_width=label_width),
            CW - label_width - 12,
            command=self._scene_picked,
        )
        self.remove_scene_box.pack(side="left")
        self.remove_scene = self.prefs.get("removalGuide", AUTO)
        if self.remove_scene == "Automatic from selection":
            self.remove_scene = AUTO
        self._advice = {}
        self._quick_remove = ""
        self._quick_free = False  # that removal waits for a press on Remove where a paid service may get the picture
        self.scene_choices = {}
        self.remove_cast = ui.Checkbox(m, CAST_OPTION, CW)
        # Both panels share this choice (web.Api.options). This panel's own file is where older builds kept it.
        self.remove_cast.set(self.api.option("removeCast", self.prefs.get("removeCast", True)))
        self.remove_cast.var.trace_add("write", lambda *_a: self._option_changed("removeCast", self.remove_cast.get()))
        self.remove_line = ui.small(m, selection_hint(self.remove_cast.get()), wrap=CW)
        # "This layer and what is below it" (on, the default) or "Whole picture": one choice for every tool, shared
        # with the browser view (web.PANEL_OPTIONS) and kept between sessions.
        self.layer_and_below = tk.BooleanVar(
            m, self.api.option(layer_scope.OPTION, self.prefs.get(layer_scope.OPTION, True)))
        self.layer_and_below.trace_add(
            "write", lambda *_a: self._option_changed(layer_scope.OPTION, bool(self.layer_and_below.get())))

        from .expand_view import ExpandView

        self.expand_view = ExpandView(self, m)
        self._thumb_busy = False
        self.prompt = ui.PromptBox(m, self.generate, self._recall)
        self._recall_at = -1

        # Create: size and destination
        self.create_rows = ui.frame(m)
        size_row = self._row(self.create_rows, "Ratio")
        self.ratio_box = ui.Select(size_row, 112, self.pick_size)
        self.ratio_box.set_values(list(generate_size.RATIOS))
        self.ratio_box.pack(side="left")
        self.mp_entry = tk.Entry(size_row, textvariable=self.megapixels, width=7, justify="right",
                                 font=self.fonts.body, bg=ui.PANEL, fg=ui.TEXT, insertbackground=ui.TEXT,
                                 relief="flat", bd=5, highlightthickness=1, highlightbackground=ui.LINE)
        self.mp_entry.pack(side="left", padx=(12, 6))
        ui.small(size_row, "MP", wrap=0).pack(side="left")
        self.size_px = ui.small(self.create_rows, "", wrap=ui.FIELD_W, anchor="center")
        self.size_px.pack(fill="x", padx=(LABEL_W + 12, 0), pady=(4, 0))
        self.target_seg = ui.Seg(
            self._row(self.create_rows, "Result as", pady=(8, 0)),
            (("image", "New image"), ("layer", "Layer in this image")),
            self.pick_target,
            ui.FIELD_W,
            12,
        )
        self.target_seg.pack(side="left")
        self.target_row = self.target_seg.master.master  # Generate shows the Size row without it
        self.target_buttons = {key: _SegKey(self.target_seg, key) for key in ("image", "layer")}

        # Options: variations and model
        self.options = ui.frame(m)
        self.var_seg = ui.Seg(
            self._row(self.options, "Variations"),
            [(n, str(n)) for n in range(1, 6)],
            self.pick_variations,
            ui.FIELD_W,
            12,
        )
        self.var_seg.pack(side="left")
        self.var_buttons = [_SegKey(self.var_seg, n) for n in range(1, 6)]
        self.model_label = tk.StringVar(value="Model")
        self.model_box = ui.Select(
            self._row(self.options, "Model", pady=(8, 0), label_var=self.model_label),
            ui.FIELD_W,
            command=self._model_picked,
            manage=lambda: self.select_view("models"),
        )
        self.model_box.pack(side="left")
        self.reference_status = ui.small(self.options, "")

        # The setup card (ComfyUI missing, no models, a download) and the job card
        self.setup = ui.Card(m)
        self._setup_key: tuple = ()
        self.job = ui.Card(m)
        j = self.job.inner
        head = ui.frame(j, PANEL)
        head.pack(fill="x")
        self.job_title = ui.text(head, "", f.bold, bg=PANEL)
        self.job_title.pack(side="left")
        self.job_model = ui.small(head, "", bg=PANEL, wrap=0)
        self.job_model.pack(side="right")
        self.progress = ui.Progress(j, CW - 24)
        self.progress.pack(fill="x", pady=(8, 0))
        self.job_text = ui.text(j, "", f.small, DIM, PANEL, CW - 24)
        self.job_text.pack(fill="x", pady=(8, 0))
        self.job_notes = ui.small(j, "", WARN, PANEL, CW - 24)  # JobState.notices; packed only while there are any
        self.preview = tk.Label(j, bg=PANEL, bd=0, highlightthickness=0)
        self.thumbs = ui.frame(j, PANEL)
        ui.caption(self.thumbs, "Generated results", PANEL).pack(anchor="w")
        self.thumb_row = ui.frame(self.thumbs, PANEL)
        self.thumb_row.pack(fill="x", pady=(8, 0))
        self.thumb_cells: list[tk.Canvas] = []
        result_actions = ui.frame(self.thumbs, PANEL)
        result_actions.pack(fill="x", pady=(8, 0))
        width = CW - 24
        third = (width - 16) // 3
        self.discard_button = ui.Button(
            result_actions, "Discard", lambda: self.keep("none"), "secondary", third, 36, PANEL
        )
        self.keep_all_button = ui.Button(
            result_actions, "Keep all", lambda: self.keep("all"), "secondary", third, 36, PANEL
        )
        self.keep_button = ui.Button(
            result_actions, "Keep", lambda: self.keep("selected"), "primary", width - 2 * third - 16, bg=PANEL
        )
        for i, button in enumerate((self.discard_button, self.keep_all_button, self.keep_button)):
            button.pack(side="left", padx=(8 if i else 0, 0))

        self.settings_view = SettingsViews(self, self.sections.bodies)
        self.models_view = self.settings_view.models
        self.references = ReferenceView(self, self.sections.bodies["references"])
        self.references.pack(fill="x")

        # The action bar at the bottom
        ui.divider(self.footer).pack(fill="x")
        self.actions = ui.frame(self.footer)
        self.actions.pack(fill="x", padx=PAD, pady=(12, PAD))
        self.go = ui.Button(self.actions, "Generate", self.generate, "primary", CW)
        self.cancel_button = ui.Button(self.actions, "Cancel", self.service.cancel, "secondary", CW, 36)

        self._build_pill()
        self._attach_tips()
        root.bind("<Escape>", lambda _e: self.service.cancel() if self.service.busy() else None)
        self.select_tab("fill")
        self.var_seg.set(self.variations.get())
        self.pick_size("1:1")
        self._update_target()

    def _attach_tips(self) -> None:
        """A tooltip for every control of the Tools section, the header and the action bar."""
        from . import tips

        c = tips.CONTROLS
        ui.tip(self.pill_canvas, lambda _event: self._pill_tip())
        self.modes.set_tips(lambda key: c.get(f"mode.{key}", ""))
        self.edit_tools.set_tips(lambda key: c.get(f"tool.{key}", ""))
        ui.tip(self.context_row, c["context"])
        self.remove_scene_box.set_tips(c["remove.kind"], self._scene_tip)
        ui.tip(self.remove_cast, c["remove.cast"])
        ui.tip(self.prompt, c["prompt"])
        self.ratio_box.set_tips(c["size"])
        ui.tip(self.mp_entry, c["size"])
        self.target_seg.set_tips(lambda key: c.get(f"target.{key}", ""))
        # Generate's pictures arrive as layers with no picker, so its Variations tip says so.
        self.var_seg.set_tips(
            lambda key: c["variations.generate" if self.tab.get() == gen.KIND else "variations"] if key else ""
        )
        self.model_box.set_tips(lambda: c["method" if self.tab.get() == "remove" else "model"], self._model_tip)
        ui.tip(self.reference_status, c["references"])
        ui.tip(self.thumbs, c["thumbs"])
        ui.tip(self.discard_button, c["discard"])
        ui.tip(self.keep_all_button, c["keep_all"])
        ui.tip(self.keep_button, c["keep"])
        ui.tip(self.go, lambda _event: c.get(f"go.{self.tab.get()}", ""))
        ui.tip(self.cancel_button, c["cancel"])

    def _pill_tip(self) -> str:
        joey = hint("bar.joey", keys=TOGGLE_KEYS)
        if not self.canvas_waiting:
            return joey
        if self.tether.available and not self.tied:
            # PhotoCraft's main window is not on screen yet, as at a first start: nothing to enlarge.
            return joey.but("Waiting for PhotoCraft's window to open. Roodini appears on it by itself.")
        return joey.but("Waiting for PhotoCraft. Enlarge its window to show Roodini.")

    def _model_tip(self, label: str) -> str:
        """What the Model (or Method) entry ``label`` is good and bad at."""
        from . import tips

        if label == ui.MANAGE:
            return tips.MANAGE
        model_id = self._model_ids.get(label)
        if canvas_cloud.manual(model_id):
            return canvas_cloud.NOTE + "\n" + model_id.split(":", 2)[-1]
        return tips.model_tip(model_id, self.refresher.get().get("rows") or [], self.tab.get()) if model_id else ""

    def _scene_tip(self, label: str) -> str:
        from . import tips

        scene = self.scene_choices.get(label)
        method = next((short_name(n) for n, i in self._model_ids.items() if scene and i == scene["method"]), "")
        return tips.scene_tip(label, scene, method)

    def _row(self, parent: tk.Misc, label: str, pady=(0, 0), *, label_var=None, label_width=LABEL_W) -> tk.Frame:
        """A label column followed by the control, packed into the returned frame."""
        row = ui.frame(parent)
        row.pack(fill="x", pady=pady)
        cell = ui.frame(row, width=label_width, height=32)
        cell.pack_propagate(False)
        cell.pack(side="left")
        caption = ui.small(cell, label, wrap=0)
        if label_var is not None:
            label_var.trace_add("write", lambda *_: caption.configure(text=label_var.get()))
        caption.pack(side="left")
        holder = ui.frame(row)
        holder.pack(side="left", padx=(12, 0))
        return holder

    def _build_pill(self) -> None:
        """The movable Joey button is the only return target while hidden."""
        self.pill = tk.Toplevel(self.root, bg=PANEL)
        self.pill.title("Roodini")
        self.pill.resizable(False, False)
        self.pill.protocol("WM_DELETE_WINDOW", self.toggle_gui)
        # Joey is the only local shortcut target while the controls are hidden.
        # On Aqua a borderless override cannot accept keyboard input.
        ui.make_borderless(self.pill, keyboard=True)
        self.pill.attributes("-topmost", True)  # dropped when tied to PhotoCraft (Windows)
        self.pill.withdraw()
        side = px(42)
        self.pill_canvas = tk.Canvas(
            self.pill, width=side, height=side, bg=PANEL, bd=0, highlightthickness=0, cursor="hand2"
        )
        self.pill_canvas.pack()
        self.pill_canvas.bind("<ButtonPress-1>", self._pill_press)
        self.pill_canvas.bind("<B1-Motion>", self._pill_drag)
        self.pill_canvas.bind("<ButtonRelease-1>", self._pill_release)
        self.gui_hidden = self.canvas_waiting = False
        self._joey_offset = px((24, 64))
        self._pill_grab: tuple[int, int, int, int] | None = None
        self.pill_canvas.create_rectangle(0, 0, side - 1, side - 1, outline=LINE, fill=PANEL)
        self.pill_canvas.create_image(side // 2, side // 2, image=ui.app_icon(px(28), PANEL))
        self._pill_width = side
        if self.root.tk.call("tk", "windowingsystem") == "aqua":
            try:
                # Keep a key window, but remove the traffic lights from the tiny tile.
                self.pill.attributes("-stylemask", ("titled", "fullsizecontentview"))
                self.pill.attributes("-appearance", "dark")
            except tk.TclError:
                # Older Aqua needs room for its standard title bar controls.
                self._pill_width = px(100)

    def new_size(self) -> None:
        """Another Interface size: the letters, and Joey with his window. The bars and cards are the workspace's."""
        scale.setup(self.root, self.prefs)
        old = self.pill
        self._build_pill()
        ui.tip(self.pill_canvas, lambda _event: self._pill_tip())
        old.destroy()
        if self.tied and self.tether.attach(self.pill):
            self._pill_owner = self.tether.hwnd
            self.pill.attributes("-topmost", False)

    def _pill_press(self, event) -> None:
        self._pill_grab = (event.x_root, event.y_root, self.pill.winfo_x(), self.pill.winfo_y())

    def _pill_drag(self, event) -> None:
        if self._pill_grab is not None:
            x0, y0, px, py = self._pill_grab
            self.pill.geometry(f"+{px + event.x_root - x0}+{py + event.y_root - y0}")

    def _pill_release(self, event) -> None:
        grab, self._pill_grab = self._pill_grab, None
        if grab is None:
            return
        if abs(event.x_root - grab[0]) < 4 and abs(event.y_root - grab[1]) < 4:
            self.toggle_gui()
            return
        self.pill.update_idletasks()
        self._position_joey((self.pill.winfo_x(), self.pill.winfo_y()))

    # scrolling -----------------------------------------------------------------------

    def _max_body(self) -> int:
        return max(200, self.root.winfo_screenheight() - FOOTER_H - 64)

    def _body_height(self) -> int:
        return self.inner.winfo_reqheight()

    def _target_height(self) -> int:
        body = min(self._body_height(), self._max_body())
        return body + FOOTER_H

    def _resize(self) -> None:
        self._resize_soon = False
        self.root.geometry(f"{W}x{self._target_height()}")

    def _inner_changed(self) -> None:
        """The body's contents changed size (a job card, a wrapped line, the models list)."""
        want = self.inner.winfo_reqheight()
        self.scroller.configure(scrollregion=(0, 0, W, want))
        if not self._resize_soon:
            self._resize_soon = True
            self.root.after_idle(self._resize)

    def _wheel(self, event) -> str | None:
        try:
            if event.widget.winfo_toplevel() is not self.root:
                return self._as_a_wheel(event)
        except (KeyError, AttributeError, tk.TclError):
            return None
        if self.inner.winfo_reqheight() <= self.scroller.winfo_height():
            return None
        num, delta = getattr(event, "num", 0), getattr(event, "delta", 0)
        if num == 4:
            px = -40
        elif num == 5:
            px = 40
        elif str(event.type) in TOUCHPAD:
            px = -swept(delta)
        elif sys.platform == "darwin":
            px = -delta * 8
        elif delta:  # Windows (and Tk 9 on X11): 120 per notch; a touchpad sends smaller steps
            px = -round(delta * 40 / 120) or (-1 if delta > 0 else 1)
        else:
            return None
        if px:
            self.scroller.yview_scroll(px, "units")
        return None

    def _as_a_wheel(self, event) -> None:
        """The cards and the setup listen to <MouseWheel> alone. Two fingers on a trackpad are <TouchpadScroll> for Tk 9 on a
        Mac, and a wheel is button 4 or 5 for Tk 8 on Linux: here both become the turns of a wheel."""
        num = getattr(event, "num", 0)
        if str(event.type) in TOUCHPAD:
            sequence, dy = "<TouchpadScroll>", swept(event.delta)
            self._swept = dy if self._swept * dy < 0 else self._swept + dy  # the other way begins anew
            turns = int(self._swept / px(TURN))
            self._swept -= turns * px(TURN)
        elif num in (4, 5) and self.root.tk.call("tk", "windowingsystem") == "x11":
            sequence, turns = f"<Button-{num}>", 1 if num == 4 else -1
        else:
            return
        widget = event.widget
        try:  # a Tk text or list has done it by itself: then only the window around it hears of it
            if widget.bind_class(widget.winfo_class(), sequence):
                widget = widget.winfo_toplevel()
        except tk.TclError:  # an older Tk, which does not know the word
            pass
        for _turn in range(min(abs(turns), 8)):
            widget.event_generate("<MouseWheel>", delta=120 if turns > 0 else -120)

    # where the windows go -------------------------------------------------------------

    def _place(self) -> None:
        from .canvas_bar import Workspace
        from .canvas_start import open_setup

        self.canvas_bars = Workspace(self)
        self.tied = False
        self._pc_rect = None
        self._pill_owner = 0
        self.root.update_idletasks()
        self._tie()
        self.canvas_bars.open()
        self.service.show_setup = lambda: self.call_soon(open_setup, self.canvas_bars)  # else the page in the browser shows it
        self.service.hand_down = lambda: self.tether.down(1, 2)  # Windows' codes of the mouse buttons

    def _tie(self) -> None:
        if not self.tied and self.tether.available and self.tether.attach(self.pill):
            self.tied = True
            self._pill_owner = self.tether.hwnd
            self._pc_rect = self.tether.rect()
            self.pill.attributes("-topmost", False)

    def _follow(self) -> None:
        """Keep Joey tied to the editor without overriding a deliberate hide."""
        if not self.tether.available:
            return
        if not self.tied:
            self._tie()
            if self.tied:
                self._position_joey()
                if not self.gui_hidden:
                    self.canvas_bars.open()
            return
        rect = self.tether.rect()
        owner = self.tether.hwnd
        # Tether can move on to a larger PhotoCraft window. Strips and cards re-attach when they are laid out.
        if owner and owner != self._pill_owner and self.tether.attach(self.pill):
            self._pill_owner = owner
        if rect is None or rect == self._pc_rect:
            return
        self._pc_rect = rect
        if (self.gui_hidden or self.canvas_waiting) and not self._pill_grab:
            self._position_joey()

    # actions ------------------------------------------------------------------------

    def call_soon(self, fn, *args) -> None:
        """Run ``fn`` on the UI thread (for other threads); picked up within 30 ms."""
        self.calls.put((fn, args))

    def _drain(self) -> None:
        try:
            if self.tether.toggle_pressed() is True or (
                self._aqua_toggle and self._aqua_toggle.poll(self._mac_shortcut)
            ):
                self.toggle_gui()
            if self.tether.pressed("help") is True:
                self._show_help()
            bars = getattr(self, "canvas_bars", None)
            if bars is not None:
                bars._alone(bars.keys.step)
                bars._alone(bars.later.step)
            while True:
                fn, args = self.calls.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        finally:
            self.root.after(30, self._drain)

    def _joey_bounds(self):
        if self.tied and self._pc_rect:
            from .canvas_bar import work_area
            return work_area(self._pc_rect)
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _position_joey(self, point=None):
        from .canvas_layout import clamp

        bounds = self._joey_bounds()
        left, top = bounds[:2]
        if point is None:
            dx, dy = self._joey_offset
            point = left + dx, top + dy
        side = px(42)
        x, y = clamp(bounds, (self._pill_width, side), point)
        self._joey_offset = x - left, y - top
        self.pill.geometry(f"{self._pill_width}x{side}+{x}+{y}")

    def _show_joey(self, *, waiting=False):
        """A small editor can recover automatically. A user hide waits for a click or hotkey."""
        ws = self.canvas_bars
        self.model_box.close()
        self._quick_remove = ""
        self.gui_hidden, self.canvas_waiting = not waiting, waiting
        strip = ws.strips.get("operations")
        point = None
        if strip and strip.point is not None:
            x, y = strip.point
            point = x + px(7), y + px(6)
        self._position_joey(point)
        ws.conceal()
        self.pill.deiconify()
        self.pill.lift()
        if self._aqua_toggle and not waiting:
            self.pill_canvas.focus_set()

    def _dismiss_joey(self):
        self.gui_hidden = self.canvas_waiting = False
        self.pill.withdraw()

    def hide(self) -> None:
        if not self.gui_hidden and not self.canvas_bars.syncing and not self.root.tk.call("grab", "current"):
            self._show_joey()

    def toggle_gui(self):
        if self.root.tk.call("grab", "current") or self.canvas_bars.syncing or self._pill_grab:
            return
        if self.gui_hidden or self.canvas_waiting or not self.canvas_bars.active:
            self.show()
        else:
            self.hide()

    def _local_release(self, _event):
        self._local_held = False

    def _local_toggle(self, _event):
        # Tk handles the companion's own focused windows on platforms without Tether.
        if not getattr(self, "_local_held", False):
            self._local_held = True
            self.toggle_gui()
        return "break"

    def show(self, action: str = "") -> None:
        """Show Canvas for the PhotoCraft menu or an explicit companion command."""
        ws = self.canvas_bars
        if self.gui_hidden:
            self._dismiss_joey()
        if not ws.open():
            return
        if action == "txt2img":
            action = gen.KIND
        if action in (gen.KIND, "fill", "expand", "select", "remove"):
            if not ws.navigate(action):  # it says why when a job or its results are in the way
                return
            if action == "remove":
                if self.remove_scene == AUTO:
                    self._quick_remove, self._quick_free = self.watcher.snapshot().get("selectionKey") or "", False
                else:
                    ws.invoke("go", None, None)
        elif action in ("engine", "models", "settings", "generation"):
            ws.panel(action)
        else:
            ws.strips["operations"].window.lift()

    def select_view(self, view: str) -> None:
        """Expand and reveal a section reached from a model menu or editor action."""
        if view not in self.sections.frames:
            return
        self.model_box.close()
        self.sections.open(view)
        if view == "models":
            self.refresh_model_visibility()
            self.refresher.wake.set()
        self.root.update_idletasks()
        y = self.sections.winfo_y() + self.sections.frames[view].winfo_y()
        self.scroller.yview_moveto(y / max(1, self._body_height()))

    def select_tab(self, key: str) -> None:
        with ui.frozen(self.root):
            self._select_tab(key)

    def _select_tab(self, key: str) -> None:
        from .engine_routes import mode_for

        # The existing server has no Expand or Create; Generate runs there with its text-to-image models.
        if self.service.app_for(key).settings.remote_fibo and key not in (gen.KIND, "select", "fill", "remove"):
            key = "fill"
        self.model_box.close()
        if key != self.tab.get():
            self._quick_remove = ""
            self._note = None
            self.model_choice.set("")
        self.tab.set(key)
        self.refresher.mode = mode_for(key)
        self.refresher.wake.set()
        self.model_label.set("Method" if key == "remove" else "Model")
        self.modes.set("fill" if key in ("expand", "txt2img") else key)
        self.edit_tools.set(key if key in dict(EDIT_TOOLS) else "fill")
        # Generate has its own reference list. Edit settings only apply to edits.
        self.sections.hidden = {"select": {"references", "generation"}, gen.KIND: {"generation"}}.get(key, set())
        self.sections.apply(self.service.app.settings.panel_layout)
        if key in PLACEHOLDERS:
            self.prompt.set_placeholder(
                "Qwen and FIBO: describe the change. SDXL and MOSS AnyPaint: describe what should appear in the selection. Select All to edit the whole image."
                if self.service.app_for(key).settings.remote_fibo and key != gen.KIND
                else PLACEHOLDERS[key]
            )
        self.go.set(label=GO[key])
        self._layout_main()
        self._fill_models()
        self._update_context()
        self._layout_footer()
        self._resize()

    def _layout_main(self) -> None:
        """Pack the tool view's parts for the current mode (12 px apart)."""
        key = self.tab.get()
        parts: list[tk.Misc] = [self.modes, self.context_row]
        if key == "select":
            parts.append(self.select_view_panel)
        if not self.service.app_for(key).settings.remote_fibo and key in dict(EDIT_TOOLS):
            parts.insert(1, self.edit_tools)
        if key == "remove":
            parts.extend((self.remove_scene_row, self.remove_line, self.remove_cast))
        if key == "expand":
            parts.append(self.expand_view)
        if key in (gen.KIND, "fill", "expand", "txt2img"):
            parts.append(self.prompt)
        # Generate picks a size only for a new image: with an image open the picture takes the canvas or selection.
        self._shown["document_open"] = self._document_open()
        if key == "txt2img" or (key == gen.KIND and not self._shown["document_open"]):
            parts.append(self.create_rows)
        if (key == "txt2img") != bool(self.target_row.winfo_manager()):
            if key == "txt2img":
                self.target_row.pack(fill="x", pady=(8, 0))  # "Result as" is Create's alone
            else:
                self.target_row.pack_forget()
        if key != "select":
            parts.append(self.options)
        if key != "select" and self._shown.get("setup"):
            parts.append(self.setup)
        if self._shown.get("job"):
            parts.append(self.job)
        old = self._shown.get("parts") or []
        if parts == old:
            return
        self._shown["parts"] = parts
        prefix = 0  # the parts that stay where they are
        while prefix < min(len(old), len(parts)) and old[prefix] is parts[prefix]:
            prefix += 1
        for w in old[prefix:]:
            w.pack_forget()
        for w in parts[prefix:]:
            w.pack(fill="x", pady=(12, 0), anchor="w")
        for card in (self.setup, self.job):
            card.lift_corners()

    def _document_open(self) -> bool:
        return bool(self.watcher.snapshot().get("document"))

    def _layout_footer(self) -> None:
        button = self.cancel_button if self.service.state.snapshot()["state"] == "running" else self.go
        if button.winfo_manager():
            return
        for b in self.actions.pack_slaves():
            b.pack_forget()
        button.pack(side="left")
        self._inner_changed()

    def single_result_edit(self, mode: str) -> bool:
        """Manual cloud models, LaMa and MAT always produce a single result."""
        return canvas_cloud.manual(self._model()) or (mode == "fill" and self._model() in PROMPT_FREE)

    def variation_count(self, mode: str) -> int:
        """Do not carry a hidden batch size into Remove or Expand.

        Automatic still compares its own repair candidates independently. In Edit it makes as many as suit the words, until somebody
        has pressed a number.
        """
        if mode in ("remove", "expand") or self._one_from_a_service or self.single_result_edit(mode):
            return 1
        automatic = mode == "fill" and not self.count_chosen and self._model() == AUTO_EDIT
        return self._automatic_count() if automatic else self.variations.get()

    _one_from_a_service = False  # while it is asked whether the next run may go to a paid service, which makes one result

    def _service_may_make_it(self, pc: dict, words: str) -> bool:
        """Whether Automatic may use a paid service for this Edit (canvas_cloud.automatic_route). That makes one result, and is never
        asked where more are wanted: for whoever has allowed it and never pressed a number everything stays as it was."""
        from . import canvas_reach

        bars = getattr(self, "canvas_bars", None)
        if bars is None or not canvas_cloud._allowed(self, True) or getattr(self.service, "layers", None):
            return False
        self._one_from_a_service = True
        try:
            return bool(canvas_cloud.automatic_route(self, "fill", pc, prompt=words, values=canvas_reach.sent(self, "fill", bars.settings["fill"]),
                                                     references=bool(self.references.current_rows()), whole=canvas_cloud.whole_edit(self, pc, prompt=words)))
        finally:
            self._one_from_a_service = False

    def _automatic_count(self) -> int:
        """How many results Automatic makes of an Edit by itself (edit_plan.plan). No mask is asked for: the number is sent along,
        and the service makes just so many (Service._edit_candidates)."""
        pc, drafts = self.watcher.snapshot(), getattr(getattr(self, "canvas_bars", None), "drafts", None)
        words = drafts["fill"].get() if isinstance(drafts, dict) else ""
        if self._service_may_make_it(pc, words):
            return 1
        whole = all_selected(getattr(self.service, "bridge", None), pc)
        key = words, whole, frozenset(self._model_ids.values())
        if getattr(self, "_counted", (None, 0))[0] != key:
            self._counted = key, len(plan_edit(words, 1.0 if whole else 0.5, key[2]))
        return max(1, min(5, self._counted[1]))

    def pick_variations(self, n: int) -> None:
        self.variations.set(n)
        self.var_seg.set(n)
        self.count_chosen = self.prefs["variationsChosen"] = True
        self.prefs["variations"] = n

    def _option_changed(self, name: str, value: bool | int) -> None:
        """A checkbox or a slider both panels show was changed: keep it for the browser view and the next
        start too. This panel's own file still gets it, which is where a build before the sharing looks."""
        self.prefs[name] = value
        self.api.set_options({name: value})

    def _follow_options(self) -> None:
        """Show what is saved for the shared checkboxes; the browser view may have changed one."""
        for name, box in (("removeCast", self.remove_cast), ("selectWhole", self.select_view_panel.whole)):
            saved = self.api.option(name, box.get())
            if saved != box.get():
                box.set(saved)
        depth = self.select_view_panel.depth
        if self.api.option("selectDepth", depth.get()) != depth.get():
            depth.set(self.api.option("selectDepth", depth.get()))
        scope = getattr(self, "layer_and_below", None)
        if scope is not None and self.api.option(layer_scope.OPTION, bool(scope.get())) != bool(scope.get()):
            scope.set(self.api.option(layer_scope.OPTION, bool(scope.get())))

    def scope_params(self, mode: str, margins=None) -> dict | None:
        """The layer choice a job is sent (``layer_scope.View.params``) for ``mode``, as the card shows it now; None,
        with the reason said, when the chosen layer is hidden. + More goes on with its first run's layer anyway."""
        choice = getattr(self, "layer_and_below", None)
        on_layer = bool(choice.get()) if choice is not None else True
        view = layer_scope.view(self.watcher.snapshot(), mode, on_layer, margins)
        if view.blocked and not getattr(self.service, "layers", None):
            bars = getattr(self, "canvas_bars", None)
            if bars is not None:
                bars.notice(view.blocked)
            self._say(view.blocked, BAD)
            return None
        return view.params

    def _fetch_thumbnail(self, key: tuple) -> None:
        """The image for the Expand editor, read once per document size (off the UI thread)."""
        self._thumb_busy = True

        def work() -> None:
            try:
                with self.service._operation_lock:
                    if self.service.busy() or self.expand_view.image_key != key:
                        return
                    image = self.service.bridge.active_image()
                    if image is None:
                        return
                    visible, _selection = self.service.bridge._snapshot(image)
                thumb = visible.copy()
                thumb.thumbnail((420, 420))
                if self.expand_view.image_key == key:
                    self.call_soon(self.expand_view.set_thumbnail, thumb)
            except Exception:  # noqa: BLE001 - the editor works without a thumbnail
                pass
            finally:
                self._thumb_busy = False

        threading.Thread(target=work, daemon=True).start()

    def pick_size(self, label: str) -> None:
        self.size_name.set(label)
        self.ratio_box.set(label)

    def creation_size(self, prompt):
        app, model, inventory = self._size_inputs(prompt)
        return generate_size.resolve(app, model, self.size_name.get(), self.megapixels.get(), **inventory)

    def crop_note(self, prompt, width, height):
        """The Generate card's line for an area longer than the model draws ("" for any other area)."""
        app, model, inventory = self._size_inputs(prompt)
        return generate_size.crop_note(app, model, width, height, **inventory)

    def layer_size(self, prompt, width, height):
        """What Generate draws for a layer of ``width`` x ``height`` (generate_size.layer), or None."""
        app, model, inventory = self._size_inputs(prompt)
        return generate_size.layer(app, model, width, height, **inventory)

    def edit_drawn(self, pc, prompt=""):
        """The Edit card's line before a run that will come out soft, and its tooltip (sharpness.line_for)."""
        return sharpness.line_for(self.service.app_for("fill"), pc, self._model(), area_label(self.service.bridge, pc),
                                  self.refresher.get().get("active") or "", prompt)

    def _size_inputs(self, prompt):
        """The engine, the model and the shown inventory that Generate's sizes are worked out from."""
        kind = self.tab.get()
        facts = self.refresher.get()
        rows = {r["id"]: r for r in facts.get("rows") or []}
        shown = {key: rows.get(key, {"name": name}) for name, key in self._model_ids.items()
                 if key != gen.AUTO and not canvas_cloud.manual(key)}
        count = len(self.references.current_rows()) if kind == gen.KIND else 0
        return self.service.app_for(kind), self._model(), {"prompt": prompt, "references": count, "rows": shown}

    def creation_params(self, prompt):
        size = self.creation_size(prompt)
        fields = {"width": size["width"], "height": size["height"]}
        if self.tab.get() == gen.KIND:
            fields.update(ratio=self.size_name.get(), megapixels=self.megapixels.get())
        return fields

    def _size_preview(self):
        if self.tab.get() not in (gen.KIND, "txt2img") or self.create_rows not in self._shown.get("parts", ()):
            return
        try:
            preview = generate_size.caption(self.creation_size(self.prompt.get().strip()))
        except ValueError as err:
            preview = str(err)
        if self.size_px.cget("text") != preview:
            self.size_px.configure(text=preview)

    def pick_target(self, value: str) -> None:
        self.target.set(value)
        self._update_target()

    def toggle_target(self) -> None:
        self.pick_target("layer" if self.target.get() == "image" else "image")

    def _update_target(self) -> None:
        self.target_seg.set(self.target.get())

    def _model(self) -> str:
        return self._model_ids.get(self.model_choice.get(), "active")

    def _scene_picked(self, label: str) -> None:
        self._cloud_picks.pop("remove", None)
        choice = self.scene_choices.get(label)
        self.remove_scene = label if choice or label == AUTO else ""
        self._quick_remove = ""
        self.prefs["removalGuide"] = self.remove_scene
        if choice and choice["method"]:
            name = next((n for n, i in self._model_ids.items() if i == choice["method"]), None)
            if name:
                self.model_choice.set(name)
                self.prefs["removal"] = name
        self._fill_models()

    def _model_picked(self, label: str) -> None:
        """The Model select: the model picked becomes the active one (Remove keeps its own choice)."""
        selected = self._model_ids.get(label)
        if self.tab.get() == "remove":
            self.remove_scene = ""
            self._quick_remove = ""
            if not canvas_cloud.manual(selected):
                self.prefs["removalGuide"] = ""
        tool = canvas_cloud.task(self)
        if canvas_cloud.manual(selected):
            self._cloud_picks[tool] = selected
        else:
            self._cloud_picks.pop(tool, None)
        outside = canvas_cloud.manual(selected) or (tool == "outpaint" and self.tab.get() == "fill")
        if self.tab.get() == "fill" and not outside:  # first: _fill_models follows it
            self.prefs["editModel"] = AUTO if selected == AUTO_EDIT else ""  # a picked model ends Automatic
        self.model_choice.set(label)
        self._fill_models()
        if outside:
            return  # Do not install a cloud model, or alter the local Edit preference.
        if self.tab.get() == "remove":
            self.prefs["removal"] = label
            return
        model_id = self._model_ids.get(label)
        if self.tab.get() == gen.KIND:
            # Generate remembers its own model; the active model is Edit's.
            self.prefs["generateModel"] = model_id or ""
            self._save_prefs()
            return
        facts = self.refresher.get()
        available = facts.get("models") or {}
        edit_models = {i for i, _n in available.get(self.tab.get(), [])}
        if model_id and model_id != facts.get("active") and model_id in edit_models:
            target_app = self.service.app_for(self.tab.get())

            def activate() -> None:
                target_app.set_active(model_id)
                self.refresher.wake.set()

            threading.Thread(target=self._safe, args=(activate,), daemon=True).start()

    def generate(self, *, canvas: bool = False) -> None:
        if self.service.busy():
            return
        if self.go.disabled:
            if self.needs_computer() and not self.computer().live:
                # PhotoCraft's own Remove entry has no button to explain itself: say why nothing starts.
                from . import canvas_start

                bars = getattr(self, "canvas_bars", None)
                if bars is not None and not canvas_start.say_off(bars):
                    bars.notice(self.computer().sentence)
            return
        kind, prompt = self.tab.get(), self.prompt.get().strip()
        if kind == "select":
            self.select_view_panel.submit("describe")
            return
        independent_removal = kind == "remove" and (
            self.service.app_for(kind).settings.remote_fibo or self._model() == TEXTURE_REMOVAL
        )
        # Generate's picture takes nothing from the document, so the edit settings do not apply to it.
        no_settings = independent_removal or kind == gen.KIND or canvas_cloud.manual(self._model())
        generation_options = {} if no_settings else self.settings_view.generation_options()
        if generation_options is None:
            self.canvas_bars.panel("generation")
            return
        # The legacy entry point can supply an explicit Remove count. Canvas
        # only shows the count for Generate and Edit.
        count = self.variation_count(kind) if canvas else self.variations.get()
        body: dict[str, Any] = {"variations": count, "seed": -1, "model": self._model()}
        if generation_options:
            body["generation_settings"] = generation_options
        try:
            if kind in ("fill", "remove"):
                from .canvas_submit import as_made

                if not as_made(self.service, self.watcher.snapshot()).get("selection"):
                    self._say(REMOVE_SELECTION if kind == "remove" else NO_SELECTION, BAD)
                    return
                body.update(
                    prompt="" if kind == "remove" else prompt, remove=kind == "remove", strength=1.0, negative=""
                )
                current_facts = self.refresher.get()
                if "source" in current_facts:
                    body["engineSource"] = current_facts["source"]
                if self.service.app_for(kind).settings.remote_fibo:
                    body.pop("strength")  # Let the selected edit model choose its tested default.
                if (
                    kind == "fill"
                    and self._reference_options(self.refresher.get())[0]
                    and self.service.reference_rows()
                ):
                    body["useReferences"] = True
                if kind == "remove":
                    removal = self._model_ids.get(self.model_choice.get(), "default")
                    if self.remove_scene == AUTO:
                        if self._advice.get("status") != "ready":
                            return
                        removal = self._advice["method"]
                        body.update(adviceKey=self._advice["key"], adviceSource=self._advice["source"])
                    body.update(removal=removal, cast=self.remove_cast.get())
                scope = self.scope_params(kind)
                if scope is None:
                    return
                body.update(scope)
                self.service.start("fill", body)
            elif kind == "expand":
                left, top, right, bottom = self.expand_view.margins()
                if not any((left, top, right, bottom)):
                    self._say("Drag the frame's edges outward, or pick a ratio.", BAD)
                    return
                body.update(prompt=prompt, negative="", left=left, top=top, right=right, bottom=bottom)
                scope = self.scope_params("expand", (left, top, right, bottom))
                if scope is None:
                    return
                body.update(scope)
                self.expand_view.begin_job()
                try:
                    self.service.start("expand", body)
                except Exception:
                    self.expand_view.end_job(False)
                    raise
            elif kind == gen.KIND:
                if not prompt:
                    self._say(gen.PROMPT_NEEDED, BAD)
                    return
                body.update(prompt=prompt, negative="")
                if not self._document_open():
                    body.update(self.creation_params(prompt))
                else:  # a new layer in the picture in front
                    scope = self.scope_params("generate")
                    if scope is None:
                        return
                    body.update(scope)
                if self.service.reference_rows(gen.KIND):
                    body["useReferences"] = True
                current_facts = self.refresher.get()
                if "source" in current_facts:
                    body["engineSource"] = current_facts["source"]
                self.service.start(gen.KIND, body)
            else:
                if not prompt:
                    self._say("Describe the image first.", BAD)
                    return
                fields = ({"width": 0, "height": 0} if self.target.get() == "layer" and self.watcher.snapshot().get("selection")
                          else self.creation_params(prompt))
                body.update(prompt=prompt, negative="", target=self.target.get(), **fields)
                self.service.start("txt2img", body)
        except Reading:
            bars = self.canvas_bars
            if kind == "remove" and self.remove_scene == AUTO:  # it may have to look at the selection again by then
                bars.later.wait(lambda free=self._quick_free: bars._remove_picked(free=free))
            else:
                bars.later.wait(lambda: self.generate(canvas=canvas))
            return
        except Exception as err:  # noqa: BLE001
            self._say(str(err), BAD)
            return
        if not no_settings:
            self.settings_view.generation_submitted()
        self._say("")
        if kind != "remove":
            self._remember(prompt)
        self._save_prefs()
        self._update()

    def _remember(self, prompt: str) -> None:
        if prompt:
            past = [p for p in self.prefs.get("prompts", []) if p != prompt]
            self.prefs["prompts"] = [prompt, *past][:30]
        self._recall_at = -1

    def keep_unsent(self, text: str, replacement: str = "") -> bool:
        """Call before a prompt field gets ``replacement``: text in it that History does not hold yet goes to the top
        of History, so a click never loses it. Text already there stays where it is. True when it was added."""
        text = text.strip()
        if not text or text == replacement.strip() or text in self.prefs.get("prompts", []):
            return False
        self._remember(text)
        self._save_prefs()
        return True

    def clear_prompts(self) -> list[str]:
        """Prompt history's Clear history: forget the prompts saved on this computer, so Up and Down recall none.
        Returns them, for Undo (``restore_prompts``)."""
        old = [text for text in self.prefs.get("prompts", []) if isinstance(text, str)]
        self.prefs["prompts"] = []
        self._recall_at = -1
        self._save_prefs()
        return old

    def restore_prompts(self, old: list[str]) -> None:
        """Undo Clear history: the cleared prompts come back after any run since, without repeats, 30 at most."""
        merged: list[str] = []
        for text in [*self.prefs.get("prompts", []), *old]:
            if isinstance(text, str) and text and text not in merged:
                merged.append(text)
        self.prefs["prompts"] = merged[:30]
        self._recall_at = -1
        self._save_prefs()

    def _recall(self, step: int) -> str:
        """Up and Down in the prompt go through the earlier prompts. Unsent text goes to the top of History first."""
        past = self.prefs.get("prompts", [])
        shown = past[self._recall_at] if 0 <= self._recall_at < len(past) else ""
        text = self.prompt.get().strip()
        if text and text != shown:
            self.keep_unsent(text)
            past = self.prefs.get("prompts", [])
            self._recall_at = past.index(text)  # Up and Down go on from the typed text, now in History
        if not past:
            return "break"
        self._recall_at = max(-1, min(len(past) - 1, self._recall_at + step))
        self.prompt.set(past[self._recall_at] if self._recall_at >= 0 else "")
        return "break"

    def keep(self, which: str) -> None:
        if not self.service.busy():
            threading.Thread(target=self._safe, args=(self.service.keep, which), daemon=True).start()

    def pick_variation(self, index: int) -> None:
        if not self.service.busy():
            threading.Thread(target=self._safe, args=(self.service.show_variation, index), daemon=True).start()

    def _safe(self, fn, *args) -> None:
        try:
            fn(*args)
        except Exception as err:  # noqa: BLE001
            self.call_soon(self._say, str(err), BAD)

    def open_page(self) -> None:
        self.select_view("models")

    def _help_key(self, topic: str) -> bool:
        """A hint shows whose section of the guide is ``topic``, or ("") it has gone: meanwhile F1 is Roodini's
        (ui.Tips). Whether F1 opens the guide now: on Windows while PhotoCraft or Roodini is in front, but never when
        another program has the key; elsewhere while Roodini itself has the keyboard (``_help_here``)."""
        self._help_shows = bool(topic)
        if not topic:
            self.tether.want("help", False)
            return False
        self._help_topic = topic
        self.tether.want("help", True)
        if self.tether.available:
            return self.tether.has("help") is True and bool(self.tether.focused_thread())
        try:
            return self.root.focus_get() is not None
        except (KeyError, tk.TclError):  # a menu or a message box has it
            return False

    def _help_here(self, _event) -> str | None:
        """F1 in one of Roodini's own windows, where nothing takes the key before Tk does. Without a hint it is about the control that
        has the keyboard: its hint may have gone just before the press, and then nothing happened."""
        if not self._help_shows:
            topic = self.canvas_bars.keys.topic()
            if not topic:
                return None
            self._help_topic = topic
        self._show_help()
        return "break"

    def _show_help(self) -> None:
        """F1 on a hint: the guide at its section, and the hint has done its work."""
        ui.answer_tip(self.root)
        self.open_guide(self._help_topic)

    def open_guide(self, topic: str = "top") -> None:
        """Open the guide in the browser at the section ``topic`` (howto.Hint.topic). Roodini's own page serves the one
        that came with this version (guide.py), so it needs no internet, and opens while a job runs or results wait."""
        address, _, key = self.page_url.partition("/?key=")
        if key and not brand.env("NO_BROWSER"):
            larger = scale.letters()  # whoever made Roodini's letters larger cannot read a page in the usual ones either
            url = f"{address}/help?key={key}{f'&size={larger}' if larger > 100 else ''}#help-{topic or 'top'}"
            # Off Tk's thread: a browser that has to start first may keep the call waiting.
            threading.Thread(target=webbrowser.open, args=(url, 2), name="Roodini guide", daemon=True).start()

    def choose_comfy(self) -> None:
        """Ask for the ComfyUI folder and use it."""
        from tkinter import filedialog

        folder = filedialog.askdirectory(parent=self.root, title="Choose your ComfyUI folder", mustexist=True)
        if not folder:
            return
        try:
            self.service.app.use_comfy_dir(folder)
        except Exception as err:  # noqa: BLE001 - says what the folder lacks
            self._say(str(err), BAD)
            return
        self.service.rescan_models()
        self.service.warm_up()
        self._say("ComfyUI found. It is starting in the background.", OK)
        self.refresher.wake.set()

    def _comfy_help(self) -> None:
        webbrowser.open(brand.install_guide((self.refresher.get() or {}).get("gpu_vendor") == "amd"))

    # updates ----------------------------------------------------------------------

    def _say(self, text: str, color: str = OK) -> None:
        """Show a generation message until its document or selection changes."""
        if not text:
            self._note = None
        else:
            self._note = (text, color, self._context_base()[0])
        self._update_context()
        if text and color == BAD:
            workspace = getattr(self, "canvas_bars", None)
            if workspace and workspace.active and not self.gui_hidden:
                workspace.notice(text)
            elif not workspace and "edit" in self.sections.collapsed:
                ui.message(self.root, text, "error")

    def refresh_model_visibility(self) -> None:
        """Reflect the saved checkbox state immediately, without rescanning the server."""
        self.models_view.update_view(self.refresher.get())
        self._fill_models()

    def _reference_options(self, facts: dict[str, Any]) -> tuple[int, str]:
        model = self._model()
        if canvas_cloud.manual(model):
            # A cloud model's own limit for the tool in use, 0 while sending pictures is off (cloud_models).
            return canvas_cloud.reference_limit(self, model), ""
        if self.tab.get() == gen.KIND:
            eligible = set(self._model_ids.values()).difference(gen._MAGIC) if model == gen.AUTO else {model}
            rows = [row for row in facts.get("rows") or [] if row["id"] in eligible]
            limit = max((row.get("generateReferenceLimit", 0) for row in rows), default=0)
            syntax = rows[0].get("generateReferenceSyntax", "") if rows and model != gen.AUTO else ""
            return limit, syntax
        if self.tab.get() == "fill":
            for row in facts.get("rows") or []:
                if row["id"] == model:
                    return row.get("max_references", 0), row.get("reference_syntax", "")
        return 0, ""

    def _fill_models(self) -> None:
        facts = self.refresher.get()
        tab = self.tab.get()
        if tab == "select":
            self.select_view_panel.update_view()
            return
        all_models = facts.get("models") or {}
        settings = self.service.app.settings
        models = {
            kind: [(model_id, name) for model_id, name in options if model_visible(settings, model_id, tab)]
            for kind, options in all_models.items()
        }
        shown_facts = {**facts, "models": models}
        if tab == "remove":
            choices = removal_choices(shown_facts, existing_server=self.service.app_for(tab).settings.remote_fibo)
            wanted = self.prefs.get("removal", "")
            if wanted == "Local removal (automatic)":
                wanted = TEXTURE_LABEL
            elif wanted and wanted not in choices:  # up to 0.54.2 a file of the artist's own was remembered by the first part of its name
                wanted = next((name for name in choices if name.endswith(YOURS) and name.split(" (")[0].strip() == wanted.strip()), wanted)
        elif tab == gen.KIND:
            # The models that start from text, under their own remembered pick (not the active Edit model).
            choices = {name: i for i, name in models.get(gen.CAPABILITY, [])}
            first = gen.default_model(choices.values(), self.prefs.get("generateModel", ""))
            if gen.offered(choices.values()):
                choices = {AUTO: gen.AUTO, **choices}
                if self.prefs.get("generateModel") == gen.AUTO:
                    first = gen.AUTO
            wanted = next((name for name, i in choices.items() if i == first), "")
        else:
            choices = (
                fill_choices(shown_facts)
                if tab == "fill"
                else {name: i for i, name in models.get(tab, [])}
            )
            wanted = facts.get("active_name") or ""
            if tab == "fill" and edit_plan.offered(set(choices.values())):
                # Automatic leads the menu and is the choice until the artist picks a model.
                choices = {AUTO: AUTO_EDIT, **choices}
                if self.prefs.get("editModel", AUTO) == AUTO:
                    wanted = AUTO
        tool = canvas_cloud.task(self)
        if self._model_tool and tool != self._model_tool:  # on a shared engine Expand has Edit's tab, but not its choice
            self.model_choice.set("")
        self._model_tool = tool
        if tool == "outpaint" and tab == "fill" and choices:
            # The shared engine always uses its automatic band planner for Expand.
            choices, wanted = {AUTO: AUTO_EDIT}, AUTO
        elif (tool == "edit" and wanted == AUTO and self.model_choice.get() not in ("", AUTO)
                and not self._cloud_picks.get(tool)):
            # Another one can stand there only because Automatic was not offered for a moment (canvas_cloud.extend).
            self.model_choice.set(AUTO)
        computer = self.computer()
        # While the computer does not answer (or its models are not read yet) the picked model or method stays: the
        # list is not known, so nothing falls back to Local or to the first model. So does a method the artist picked
        # that this computer does not have at all (hidden ones still fall back, as they always did).
        keep = not computer.live
        if tab == "remove" and self.remove_scene != AUTO and wanted:
            keep = keep or wanted not in removal_choices(
                facts, existing_server=self.service.app_for(tab).settings.remote_fibo)
        current = canvas_cloud.extend(self, choices, wanted, keep=keep)
        self._model_ids = choices
        names = list(choices)
        if self.model_box.values != names:
            self.model_box.close()
            self.model_box.set_values(names)
        if self.model_choice.get() != current:
            self.model_choice.set(current)
        if current and current not in choices and keep:
            shown = current  # kept while the list is unknown, or not on this computer
        elif current == canvas_cloud.UNAVAILABLE:
            shown = current
        elif names and not current:
            shown = "Choose model…"
        elif not facts and tab != "remove" and not names:
            shown = "Checking..."
        elif not names:
            has_options = bool(
                all_models.get(gen.CAPABILITY if tab == gen.KIND else tab)
                or (tab == "remove" and all_models.get("fill"))
            )
            shown = "No models shown" if has_options else NO_MODELS
        else:
            shown = current
        self.model_box.set(shown)
        waiting_for_advice = False
        if tab == "remove":
            available = [i for i, _ in models.get("remove", [])]
            self.scene_choices = {
                r["scene"]: r for r in removal_scenes(available, self.service.app_for(tab).settings.remote_fibo)
            }
            values = [AUTO, SCENE_PLACEHOLDER, *self.scene_choices]
            if self.remove_scene_box.values != values:
                self.remove_scene_box.set_values(values)
            scene = self.scene_choices.get(self.remove_scene)
            if scene and scene["method"] and scene["method"] != choices.get(current):
                self.remove_scene, scene = "", None
            hint = selection_hint(self.remove_cast.get())  # it promises the shadow look-up only while that is on
            tip = scene["tip"] if scene else hint
            if self.remove_scene == AUTO:
                if self.gui_hidden or self.canvas_waiting:
                    self._advice = {}
                elif computer.remote and not computer.live:
                    # Automatic waits for its computer: it never runs Local repair in the place of the methods there.
                    self._advice = {"status": "offline", "tip": computer.sentence}
                elif (
                    self.service.app_for(tab).settings.remote_fibo
                    and facts.get("comfy_ok", True)
                    and "active" not in facts
                ):
                    self._advice = {"status": "loading", "tip": "Checking available removal methods…"}
                else:
                    self._advice = self.service.removal_advice(available)
                tip = self._advice.get("tip", hint)
                label = next((n for n, i in choices.items() if i == self._advice.get("displayMethod")), "")
                waiting_for_advice = self._advice.get("status") != "ready" or not label
                if label:
                    self.model_choice.set(label)
                    self.model_box.set(label)
                else:
                    self.model_box.set(
                        "Choose a method…" if self._advice.get("status") != "sampling" else "Reading selection…"
                    )
            self.remove_scene_box.set(self.remove_scene or SCENE_PLACEHOLDER)
            self.remove_line.configure(text=tip)
        busy = self.service.busy()
        limit, syntax = self._reference_options(facts)
        self.references.refresh(limit, syntax, busy)
        count = len(self.references.rows)
        if count:
            label = f"{count} reference image" + ("s" if count != 1 else "")
            if not limit and tab == gen.KIND:
                label += " · change model or clear references"
            elif not limit:
                label += " kept for a compatible model"
            elif count > limit:
                label += f" attached · this model allows {limit}"
            else:
                label += " attached"
            if self.reference_status.cget("text") != label:
                self.reference_status.configure(text=label)
            if not self.reference_status.winfo_manager():
                self.reference_status.pack(anchor="w", pady=(6, 0))
        elif self.reference_status.winfo_manager():
            self.reference_status.pack_forget()
        # An Edit whose model takes no references runs without them only when the artist says so ("Run without
        # references"), a cloud model's as a local one's.
        blocked_refs = (tab == gen.KIND or bool(limit)) and (count > limit or self.references.adding)
        waiting = self.needs_computer() and not computer.live  # the computer must answer first
        self.go.set(disabled=busy or waiting_for_advice or self.model_choice.get() not in choices or blocked_refs
                    or waiting)

    def _context_base(self) -> tuple[str, str, str]:
        """(text, colour, icon) for the line under the modes."""
        snap = self.watcher.snapshot()
        doc, sel, tab = snap.get("document"), snap.get("selection"), self.tab.get()
        if not snap.get("connected"):
            return "Waiting for PhotoCraft...", DIM, "info"
        if snap.get("waiting"):
            return (
                "PhotoCraft is not answering. If its window is minimized or covered, bring it into view.",
                WARN,
                "warn",
            )
        if tab == "txt2img":
            if doc and sel and self.target.get() == "layer":
                return f"A layer in {doc['name']}, on the selection ({sel[2]} x {sel[3]} px)", DIM, "selection"
            return "Makes a new image" + (f", or a layer in {doc['name']}" if doc else ""), DIM, "image"
        if tab == gen.KIND:  # works with no image open too: it makes one
            if not doc:
                return "Makes a new image", DIM, "image"
            if sel:
                return f"{doc['name']} · new layer in the selection ({sel[2]} × {sel[3]} px)", DIM, "selection"
            return f"{doc['name']} · new layer, {doc.get('width', 0)} × {doc.get('height', 0)} px", DIM, "image"
        if not doc:
            return "Open a picture in PhotoCraft.", DIM, "image"
        if tab == "select":
            if self.service.layers:
                return "Keep or discard the results before changing the selection.", WARN, "info"
            detail = f"selection {sel[2]} × {sel[3]} px" if sel else "no selection"
            return f"{doc['name']} · {detail}", DIM, "selection"
        if tab in ("fill", "remove"):
            if sel:
                return f"{doc['name']} · selection {sel[2]} x {sel[3]} px", DIM, "selection"
            return (REMOVE_SELECTION if tab == "remove" else NO_SELECTION), DIM, "selection"
        if not self.expand_view.job_active:  # the canvas grows round by round while it runs
            self.expand_view.set_image(doc["name"], int(doc["width"]), int(doc["height"]))
        if self.expand_view.needs_thumbnail and not self._thumb_busy and not self.service.busy():
            self._fetch_thumbnail(self.expand_view.image_key)
        return f"{doc['name']} · drag the frame to the new canvas size", DIM, "image"

    def _update_context(self) -> None:
        text, color, mark = self._context_base()
        if self._note is not None:
            if self._note[2] != text:
                self._note = None  # what it was about changed (a selection was made, ...)
            else:
                text, color = self._note[0], self._note[1]
                mark = {BAD: "error", OK: "check", WARN: "warn"}.get(color, "info")
        key = (text, color, mark)
        if self._shown.get("context") != key:
            self._shown["context"] = key
            self.context.configure(text=text, fg=color)
            # Only status notes carry an icon; without one the text starts at the left edge.
            if mark in NEUTRAL_MARKS:
                if self.context_icon.winfo_manager():
                    self.context_icon.pack_forget()
                    self.context.pack_configure(padx=0)
            else:
                self.context_icon.configure(image=ui.icon(mark, color, 14, BG))
                if not self.context_icon.winfo_manager():
                    self.context_icon.pack(side="left", anchor="n", pady=(1, 0), before=self.context)
                    self.context.pack_configure(padx=(6, 0))

    def _mind_the_front(self) -> None:
        """Another program has come to the front, as with Alt+Tab: the hint that shows goes. It lies above the windows
        of every program, and would stay there until the pointer moves."""
        if not self.tether.available:
            return
        front = bool(self.tether.focused_thread())
        if self._in_front and not front:
            ui.hide_tip(self.root)
        self._in_front = front

    def _tick(self) -> None:
        try:
            while True:
                fn, args = self.calls.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        try:
            self._mind_the_front()
            self._follow()
            self._update()
            self.canvas_bars.sync()
        finally:
            self._tidy()
            self.root.after(250, self._tick)

    @staticmethod
    def _tidy() -> None:
        """Python's garbage collection at Python's own limits, but on Tk's thread alone (``run``). On any other one a
        picture or variable of a closed card that it frees asks Tk's thread to delete it and waits for the answer.
        Where that one waits too, for a lock held there or for that very thread to start, both stand still for good,
        and PhotoCraft with them as soon as its window is minimized or closed."""
        if gc.isenabled():
            return  # not the running program
        count, limit = gc.get_count(), gc.get_threshold()
        due = [generation for generation in range(3) if 0 < limit[generation] < count[generation]]
        if due:
            gc.collect(due[-1])

    def computer(self, mode: str | None = None) -> engine_link.Computer:
        """The computer of a tool (the current one by default), as every bar and card tells it: the same words for
        each tool on one computer, whatever its method. A cloud model picked by hand names its provider instead."""
        from .engine_routes import mode_for

        tab = self.tab.get()
        current = mode_for(tab) if tab in ("generate", "select", "fill", "remove", "expand", "txt2img") else "edit"
        mode = mode or current
        model = self._model()
        cloud = canvas_cloud.provider_name(model) if mode != "select" and canvas_cloud.manual(model) else ""
        facts = self.refresher.get() if mode == current else None
        return engine_link.tool_state(self.service, mode, facts, cloud=cloud)

    def needs_computer(self) -> bool:
        """Whether the current tool's run uses its computer: not a cloud model, Select's guidance or Local repair.
        Automatic Remove waits for a remote computer, whatever method its last advice showed; on Roodini's own
        engine it may still pick Local repair."""
        tab, model = self.tab.get(), self._model()
        if tab == "select" or canvas_cloud.manual(model):
            return False
        if tab == "remove" and self.remove_scene == AUTO:
            # On Roodini's own engine Automatic may pick a patch without AI; but where that engine is stopped and
            # nothing starts it, Automatic picks the removal model it has there and fails (live, round 4 follow-up):
            # Remove waits as it does for that model, and says that Patch without AI still works.
            computer = self.computer()
            return computer.remote or computer.state == engine_link.NOT_RUNNING
        return not (tab == "remove" and model == TEXTURE_REMOVAL)

    def _update(self) -> None:
        facts = self.refresher.get()
        self.sections.apply(self.service.app.settings.panel_layout)
        self._follow_options()
        if self.tab.get() == gen.KIND and self._document_open() != self._shown.get("document_open"):
            self._layout_main()  # an image opened or closed: Generate's Size row comes or goes
        self._update_context()
        self._fill_models()
        self._size_preview()
        if self._quick_remove:
            if (
                self.gui_hidden or self.canvas_waiting
                or self._quick_remove != self.watcher.snapshot().get("selectionKey")
                or self._advice.get("status") in ("paused", "empty", "unavailable")
            ):
                self._quick_remove = ""
            elif not self.go.disabled:
                self._quick_remove = ""
                from . import part_wait  # it stands on the cards

                if (ws := getattr(self, "canvas_bars", None)) is not None and part_wait.asks(ws):
                    pass  # the line under the bar has the question
                elif not (self._quick_free and canvas_cloud.automatic_route(self, "remove", self.watcher.snapshot())):
                    self.generate(canvas=True)
        self._update_setup(facts)
        from .panels import visibility_key
        hidden = visibility_key(self.service.app.settings)
        if facts.get("rows") is not self._shown.get("rows") or hidden != self._shown.get("hidden"):
            # new facts (a look every few seconds): the models list follows, shown or not
            self._shown["rows"] = facts.get("rows")
            self._shown["hidden"] = hidden
            self.settings_view.update_view(facts)

        st = self.service.state.snapshot()
        self.cancel_button.set(
            disabled=bool(st.get("committing")), label="Adding result..." if st.get("committing") else "Cancel"
        )
        self._update_job(st)
        self._layout_footer()
        if st["state"] != self._last_state and st["state"] in ("done", "error"):
            self.refresher.wake.set()
        self._last_state = st["state"]

    def _update_setup(self, facts: dict[str, Any]) -> None:
        """The setup card: ComfyUI not found, a download running, or no models yet."""
        key: tuple = ()
        if self.tab.get() == "remove" and self._model() == TEXTURE_REMOVAL:
            pass  # Nearby texture runs inside PhotoCraft, including when ComfyUI is offline.
        elif self.service.app_for(self.tab.get()).settings.remote_fibo and facts.get("error"):
            label = self.service.app_for(self.tab.get()).source_label()
            key = ("remote", "warn", WARN, f"{label} is unavailable", str(facts["error"]), ())
        elif facts and not facts.get("comfy_ok", True):
            key = (
                "comfy",
                "warn",
                WARN,
                "AI engine not found",
                choose_card_line(facts.get("gpu_vendor") == "amd" and sys.platform != "win32"),
                (("Choose folder", "accent", self.choose_comfy), ("How to install", "secondary", self._comfy_help)),
            )
        elif facts.get("download"):
            d = facts["download"]
            key = ("download", "download", ACCENT, f"Downloading {short_name(d['name'])}", "You can keep working.", ())
        elif facts.get("comfy_ok") and not (facts.get("models") or {}).get(
            gen.CAPABILITY if self.tab.get() == gen.KIND else "fill"
        ):
            key = (
                "models",
                "warn",
                WARN,
                *(
                    gen.no_models(bool(self.service.app_for(self.tab.get()).settings.remote_fibo))
                    if self.tab.get() == gen.KIND
                    else (
                        NO_MODELS,
                        "Install at least one model to start. LaMa and DreamShaper 8 (2.2 GB) cover every tool.",
                    )
                ),
                (("Open model manager", "accent", lambda: self.select_view("models")),),
            )
        shown_key = (*key[:5], tuple(b[0] for b in key[5])) if key else ()
        if shown_key != self._setup_key:
            self._setup_key = shown_key
            self._build_setup(key)
        if key and key[0] == "download":
            fraction = facts["download"]["fraction"]
            self.setup_percent.configure(text=f"{int(fraction * 100)}%")
            self.setup_bar.set(fraction)
        was = self._shown.get("setup")
        self._shown["setup"] = bool(key)
        if was != bool(key):
            self._layout_main()

    def _build_setup(self, key: tuple) -> None:
        inner = self.setup.inner
        for child in inner.winfo_children():
            child.destroy()
        if not key:
            return
        kind, mark, color, title, line, buttons = key
        f = self.fonts
        head = ui.frame(inner, PANEL)
        head.pack(fill="x")
        tk.Label(head, image=ui.icon(mark, color, 16, PANEL), bg=PANEL, bd=0).pack(side="left")
        ui.text(head, title, f.bold, bg=PANEL).pack(side="left", padx=(8, 0))
        self.setup_percent = ui.small(head, "", bg=PANEL, wrap=0)
        self.setup_percent.pack(side="right")
        if kind == "download":
            self.setup_bar = ui.Progress(inner, CW - 24)
            self.setup_bar.pack(fill="x", pady=(8, 0))
        ui.small(inner, line, bg=PANEL, wrap=CW - 24).pack(fill="x", pady=(8, 0))
        if buttons:
            row = ui.frame(inner, PANEL)
            row.pack(fill="x", pady=(8, 0))
            n = len(buttons)
            width = (CW - 24 - 8 * (n - 1)) // n
            for i, (label, style, command) in enumerate(buttons):
                w = width if i < n - 1 else CW - 24 - (width + 8) * (n - 1)
                button = ui.Button(row, label, command, style, w, 32, PANEL)
                button.pack(side="left", padx=(8 if i else 0, 0))
                ui.tip(button, SETUP_TIPS.get(label, ""))
        self.setup.lift_corners()

    def _update_job(self, st: dict[str, Any]) -> None:
        # A notice before any job (a settings file that could not be read) needs the card too, or it is never seen here.
        shown = st["state"] != "idle" or bool(st["variations"]) or bool(st.get("notices"))
        if self._shown.get("job") != shown:
            self._shown["job"] = shown
            self._layout_main()
        if not shown:
            self._update_preview(st)
            self._update_variations(st)
            return
        title = st["title"] or (gen.TITLE if st["kind"] == gen.KIND else st["kind"])
        if self.job_title.cget("text") != title:
            self.job_title.configure(text=title)
        model = short_name(st["model"] or "")
        if self.job_model.cget("text") != model:
            self.job_model.configure(text=model)
        elapsed = int(st["elapsed"])
        clock = f"{elapsed // 60}:{elapsed % 60:02d}"
        if st["state"] == "running":
            text, color, font = f"{st['text']} · {clock}", DIM, self.small
        elif st["state"] == "done":
            text = st["message"] if st["kind"] == "select" else st.get("removalSummary") or f"Done in {clock}."
            color, font = OK, self.fonts.body
        elif st["state"] == "cancelled":
            text, color, font = st["message"], DIM, self.fonts.body
        else:
            text, color, font = st["message"], BAD, self.fonts.body
        if (self.job_text.cget("text"), str(self.job_text.cget("fg"))) != (text, color):
            self.job_text.configure(text=text, fg=color, font=font)
        # What the service adds about this job: a shadow taken along, an engine too busy to look for one, what
        # Automatic did. The browser view lists the same notices; without them a wider removal would be silent here.
        notes = "\n".join(st.get("notices") or ())
        if self.job_notes.cget("text") != notes:
            self.job_notes.configure(text=notes)
            if notes:
                self.job_notes.pack(fill="x", pady=(8, 0), after=self.job_text)
            else:
                self.job_notes.pack_forget()
            self.job.lift_corners()
        self.progress.set(st["fraction"], OK if st["state"] == "done" else ACCENT)
        self._update_preview(st)
        self._update_variations(st)

    def _update_preview(self, st: dict[str, Any]) -> None:
        in_editor = self.expand_view.job_active
        if st["state"] != "running":
            self.preview.pack_forget()
            if in_editor:
                self.expand_view.end_job(st["state"] == "done")
            return
        if st["previewSeq"] == self._preview_seq:
            return
        self._preview_seq = st["previewSeq"]
        with self.service.state.lock:
            data = self.service.state.preview
        if not data:
            self.preview.pack_forget()
            return
        if in_editor:  # the new area fills in where the frame was dragged
            try:
                with Image.open(io.BytesIO(data)) as im:
                    rect = st.get("previewRect")
                    self.expand_view.show_preview(im.copy(), tuple(rect) if rect else None)
            except Exception:  # noqa: BLE001 - a bad frame is skipped
                pass
            self.preview.pack_forget()
            return
        try:
            with Image.open(io.BytesIO(data)) as im:
                im = im.convert("RGB")
                im.thumbnail(PREVIEW_MAX)
                frame = photo(rounded(im, 4, PANEL))
        except Exception:  # noqa: BLE001 - a bad frame is skipped
            return
        self._images = [frame, *[i for i in self._images if i is not frame][:8]]
        self.preview.configure(image=frame)
        if not self.preview.winfo_manager():
            before = {"before": self.thumbs} if self.thumbs.winfo_manager() else {}
            self.preview.pack(pady=(12, 0), **before)
            self.job.lift_corners()

    def _update_variations(self, st: dict[str, Any]) -> None:
        names = tuple(st["variations"])
        if not names:
            self.thumbs.pack_forget()
            if self._thumbs_for:
                self._clear_thumbnails()
            return

        disabled = st["state"] == "running" or self.service.busy()
        for button in (self.discard_button, self.keep_all_button, self.keep_button):
            button.set(disabled=disabled)
        columns = min(len(names), THUMB_COLUMNS)
        key = (st.get("variationSet", 0), names, columns)
        changed = key != self._thumbs_for
        if changed:
            layers = tuple(self.service.layers)
            if len(layers) != len(names):
                return  # the job is publishing a new batch; poll the settled list next tick
            old_set, old_names, old_columns = self._thumbs_for or (None, (), 0)
            if old_set != key[0] or old_columns != columns or names[: len(old_names)] != old_names:
                self._clear_thumbnails()
            self._add_thumbnails(layers, columns)
            self._thumbs_for = key
        state_key = (st["shown"], disabled)
        if changed or state_key != self._shown.get("thumb_state"):
            for index, cell in enumerate(self.thumb_cells):
                selected = index == st["shown"]
                cell.itemconfigure("selected", state="normal" if selected else "hidden")
                cell.itemconfigure("number", fill=TEXT if selected else DIM)
                cell.configure(cursor="" if disabled else "hand2")
            self._shown["thumb_state"] = state_key
        if not self.thumbs.winfo_manager():
            self.thumbs.pack(fill="x", pady=(12, 0))
        if changed:
            self.job.lift_corners()

    def _clear_thumbnails(self) -> None:
        for child in self.thumb_row.winfo_children():
            child.destroy()
        self.thumb_cells = []
        self._thumbs_for = ()

    def _add_thumbnails(self, layers: tuple, columns: int) -> None:
        width = (CW - 24 - 8 * (columns - 1)) / columns if columns > 1 else 140
        start = len(self.thumb_cells)
        for index, layer in enumerate(layers[start:], start=start):
            row, column = divmod(index, columns)
            x0 = round(column * (width + 8))
            cw = round((column + 1) * (width + 8) - 8) - x0
            cell = tk.Canvas(self.thumb_row, width=cw, height=100, bg=PANEL, bd=0, highlightthickness=0)
            cell.grid(row=row, column=column, padx=(8 if column else 0, 0), pady=(6 if row else 0, 0))
            cell.create_rectangle(1, 1, cw - 1, 79, outline=ACCENT, width=2, tags="selected", state="hidden")
            try:
                im = Image.frombytes("RGBA", (layer.origin.width, layer.origin.height), layer.rgba)
                # The live preview replaces its own image repeatedly during an append.
                # Each result cell owns its thumbnail so it stays visible through that.
                cell.thumbnail = photo(cover(im, cw - 8, THUMB_H, 2))
                cell.create_image(4, 4, image=cell.thumbnail, anchor="nw")
            except Exception:  # noqa: BLE001
                pass
            caption = thumb_caption(index, getattr(layer, "label", ""), cw)
            cell.create_text(cw / 2, 92, text=caption, font=self.small, fill=DIM, tags="number")
            cell.bind("<Button-1>", lambda _e, i=index: self.pick_variation(i))
            ui.tip(cell, ui.tip_of(self.thumbs))
            self.thumb_cells.append(cell)

    def _keep_for_update(self) -> None:
        """Roodini leaves for its update, whoever asked for it and wherever: what stands in the prompt boxes goes along."""
        from . import canvas_update

        try:
            canvas_update.on_leave(self.canvas_bars)
        except Exception as err:  # noqa: BLE001 - nothing that would keep Roodini from closing
            print("the prompt boxes were not kept:", err)

    def _a_save_goes_on(self) -> bool:
        """Save a picture… is still at it. PhotoCraft may be closed by now and its layers gone with it: that file is all there will be, so
        Roodini ends after it, ``SAVE_LASTS`` seconds later at the most. ``not_saved`` has what to say if it came to nothing."""
        from . import canvas_save

        goes, now = canvas_save.unfinished(self.service), time.monotonic()
        if goes and not self._saves_at_the_end:
            self._save_until = now + SAVE_LASTS
        self._saves_at_the_end += [save for save in goes if save not in self._saves_at_the_end]
        self.not_saved = next((save.lost for save in self._saves_at_the_end if not save.saved), "")
        waits = bool(goes) and now < self._save_until
        if waits:  # the toolbars of a PhotoCraft that has gone would lie on the desktop: only the card that says "Saving…" stays
            stays = getattr(self.canvas_bars.side, "window", None)
            for window in self.root.winfo_children():
                if isinstance(window, tk.Toplevel) and window is not stays:
                    window.withdraw()
        return waits

    def run(self, alive, *, editor_pid=None) -> bool:
        """Tk's loop until ``alive()`` turns false (PhotoCraft closed), or until the person quits Roodini on a Mac: then True."""
        gc.disable()  # from here on ``_tidy`` alone collects
        quits: list[bool] = []

        def ends() -> None:
            if self._a_save_goes_on() is True:
                self.root.after(200, ends)
                return
            self._keep_for_update()
            self._save_prefs()
            self.root.destroy()

        def check() -> None:
            if not alive():
                ends()
                return
            self.root.after(1000, check)

        def quit_() -> None:
            if not quits:
                quits.append(True)
                self.root.after(1, ends)

        self.root.after(1000, check)
        if sys.platform == "darwin":
            from . import mac_menu, starting
            from .mac_shortcut import MacShortcut

            starting.on_quit(self.root, quit_)  # as when PhotoCraft closes, not Tk's own end on the spot
            try:
                self.mac_menu = mac_menu.install(self)
            except tk.TclError:
                pass  # Standard Tk menus are optional on older Aqua installations.
            try:
                self._mac_shortcut = MacShortcut(editor_pid)
            except (AttributeError, OSError):
                pass  # The local Tk binding and Joey remain available.
        self.tether.start_shortcut()
        try:
            self.root.mainloop()
        finally:
            self.tether.close_shortcut()
            if self._mac_shortcut:
                self._mac_shortcut.close()
                self._mac_shortcut = None
        self._save_prefs()
        return bool(quits)


def thumb_caption(index: int, label: str, width: int) -> str:
    """Under a result: its number and, for a removal, the method that made it, cut to the cell."""
    caption = f"{index + 1} · {label}" if label else str(index + 1)
    room = max(3, int((width - 6) / 6.5))
    return caption if len(caption) <= room else caption[: room - 1] + "…"


class _SegKey:
    """One choice of a segmented control, with ``invoke()`` (as a button had)."""

    def __init__(self, seg: ui.Seg, key: Any) -> None:
        self.seg, self.key = seg, key

    def invoke(self) -> None:
        self.seg.invoke(self.key)


def tk_available() -> bool:
    """True when Tk can open a window here (Python has Tk, and there is a display)."""
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except Exception:  # noqa: BLE001 - no Tk or no display
        return False
