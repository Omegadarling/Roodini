# SPDX-License-Identifier: Apache-2.0
"""Offline menu inventory shared by Canvas and the browser. No credentials or consent here.

Which tools show a model: the artist's own choice, saved in cloud-models.json, whenever there is one (``added``, and
``off`` for a model they took out of every menu), and otherwise the model's best-of tools (``CloudModel.default_on``).
An update never resets a saved choice; a new model it brings is offered at once only where it is in the best-of list,
and is otherwise in the catalog, switched off. The file stays as 0.50 reads it (version 1): ``off`` is a key it
ignores."""

from __future__ import annotations

import json
from pathlib import Path

from . import cloud_catalog
from .cloud_models import TOOLS as _TOOLS
from .engine_routes import write_json

REFRESHABLE = ("openrouter",)
TASKS = tuple(_TOOLS)  # the menus' tools: generate, edit, remove, outpaint


def tools(row):
    """The tools that can show a catalog row's model (Edit covers both kinds of edit)."""
    tasks = row.get("tasks") or ()
    return [tool for tool, covered in _TOOLS.items() if set(covered) & set(tasks)]


def _selection(row, modes):
    able = tools(row)
    if not isinstance(modes, list) or not all(isinstance(m, str) for m in modes):
        raise ValueError("Choose supported operations for this cloud model.")
    modes = ["edit" if m == "instruct" else m for m in modes]  # a row's own tasks: the Edit tool covers both edits
    if any(m not in TASKS or m not in able for m in modes):
        raise ValueError("Choose supported operations for this cloud model.")
    return [m for m in TASKS if m in modes]


def _defaults(row):
    return [tool for tool in TASKS if tool in (row.get("default_on") or ()) and tool in tools(row)]


class CloudMenu:
    """Access under the settings lock. Commit preferences only after a successful atomic write."""

    def __init__(self, directory):
        self.path = Path(directory) / "cloud-models.json"
        self.base = {row["id"]: row for row in cloud_catalog.builtin()}
        self.rows = self.base.copy()
        self.added = {}  # the artist's choices: id -> tools
        self.off = set()  # models the artist took out of every menu, best-of ones included
        self.missing = set()
        try:
            data = json.loads(self.path.read_text("utf-8"))
            if not isinstance(data, dict) or data.get("version") != 1:
                return
            cached = {}
            for raw in data["catalog"]:
                try:
                    row = cloud_catalog.validate(raw)
                    if row["provider"] in REFRESHABLE:
                        cached[row["id"]] = row
                except (KeyError, TypeError, ValueError):
                    continue
            # The refreshed catalog supersedes the offline starter list, including delistings.
            providers = {row["provider"] for row in cached.values()}
            self.rows = {
                k: v for k, v in self.base.items() if v["provider"] not in providers
            }
            self.rows.update(cached)
            for key, modes in data["added"].items():
                if key in self.rows:
                    try:
                        selected = _selection(self.rows[key], modes)
                    except ValueError:
                        continue
                    if selected:
                        self.added[key] = selected
            self.missing = set(data["missing"]).intersection(self.added)
            off = data.get("off", [])
            if isinstance(off, list):
                self.off = {key for key in off if isinstance(key, str) and key in self.rows and key not in self.added}
        except (
            OSError,
            ValueError,
            KeyError,
            AttributeError,
            RecursionError,
            TypeError,
        ):
            self.rows, self.added, self.missing, self.off = self.base.copy(), {}, set(), set()

    def modes(self, key):
        """The tools showing this model now: the artist's choice, else its best-of tools."""
        if key in self.added:
            return list(self.added[key])
        if key in self.off or key in self.missing or key not in self.rows:
            return []
        return _defaults(self.rows[key])

    def shown(self):
        """{id: tools} of every model some menu shows now."""
        return {key: modes for key in self.rows if (modes := self.modes(key))}

    def _save(self, rows, added, missing, off):
        catalog = [v for v in rows.values() if v["provider"] in REFRESHABLE]
        try:
            write_json(
                self.path,
                {
                    "version": 1,
                    "catalog": catalog,
                    "added": added,
                    "missing": sorted(missing),
                    "off": sorted(off),
                },
            )
        except OSError:
            raise RuntimeError(
                "Could not save the model list. Check your Roodini profile folder."
            ) from None
        self.rows, self.added, self.missing, self.off = rows, added, missing, off

    def status(self):
        # Only public display fields go to a UI, never a provider response or request parameters. "tasks" are the
        # tools a model can be shown in, as the menus count them.
        return [
            {
                "id": k,
                "provider": row["provider"],
                "name": row["name"],
                "tasks": tools(row),
                "modes": self.modes(k),
                "added": bool(self.modes(k)),
                "available": k not in self.missing,
                "price": row.get("price", ""),
                "unconfirmed": row.get("unconfirmed", ""),
            }
            for k, row in self.rows.items()
        ]

    def set_model(self, key, modes):
        if not isinstance(key, str) or key not in self.rows:
            raise ValueError("Choose a model in the catalog.")
        selected = _selection(self.rows[key], modes)
        rows, added, missing, off = self.rows.copy(), self.added.copy(), self.missing.copy(), self.off.copy()
        if selected:
            if key in missing:
                raise ValueError("This model is no longer available.")
            added[key] = selected
            off.discard(key)
        else:
            added.pop(key, None)
            off.add(key)  # stays out of the menus, even where an update puts it in the best-of list
            if key in missing:
                missing.remove(key)
                off.discard(key)
                del rows[key]
        self._save(rows, added, missing, off)

    def update(self, provider, inventory):
        if provider not in REFRESHABLE:
            raise ValueError("This provider uses the included catalog.")
        found = {}
        for raw in inventory:
            row = cloud_catalog.validate(raw)
            if row["provider"] != provider:
                raise ValueError("Unexpected model provider.")
            found[row["id"]] = row
        if not found:
            raise ValueError("No compatible image models found.")
        rows = {k: v for k, v in self.rows.items() if v["provider"] != provider}
        rows.update(found)
        missing = set(self.added).difference(rows)
        for key in sorted(missing):
            rows[key] = self.rows[key]
        self._save(rows, self.added, missing, {key for key in self.off if key in rows})

    def require(self, key, task):
        """The catalog row of a model a menu shows for this task's tool ("instruct" is Edit's)."""
        from .cloud_models import tool_of

        if (
            not isinstance(key, str)
            or key in self.missing
            or key not in self.rows
            or tool_of(task) not in self.modes(key)
            or task not in self.rows[key]["tasks"]
        ):
            raise ValueError(
                "Add this model for the current operation in Manage models."
            )
        return self.rows[key]
