# SPDX-License-Identifier: Apache-2.0
"""Offline menu inventory shared by Canvas and the browser. No credentials or consent here."""

from __future__ import annotations

import json
from pathlib import Path

from . import cloud_catalog
from .engine_routes import write_json

REFRESHABLE = ("openrouter",)
TASKS = ("generate", "edit", "remove", "outpaint")


def _selection(row, modes):
    if not isinstance(modes, list) or any(
        not isinstance(m, str) or m not in TASKS or m not in row["tasks"] for m in modes
    ):
        raise ValueError("Choose supported operations for this cloud model.")
    return [m for m in TASKS if m in modes]


class CloudMenu:
    """Access under the settings lock. Commit preferences only after a successful atomic write."""

    def __init__(self, directory):
        self.path = Path(directory) / "cloud-models.json"
        self.base = {row["id"]: row for row in cloud_catalog.builtin()}
        self.rows = self.base.copy()
        self.added = {}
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
        except (
            OSError,
            ValueError,
            KeyError,
            AttributeError,
            RecursionError,
            TypeError,
        ):
            self.rows, self.added, self.missing = self.base.copy(), {}, set()

    def _save(self, rows, added, missing):
        catalog = [v for v in rows.values() if v["provider"] in REFRESHABLE]
        try:
            write_json(
                self.path,
                {
                    "version": 1,
                    "catalog": catalog,
                    "added": added,
                    "missing": sorted(missing),
                },
            )
        except OSError:
            raise RuntimeError(
                "Could not save the model list. Check your OpenFill profile folder."
            ) from None
        self.rows, self.added, self.missing = rows, added, missing

    def status(self):
        # Only public display fields go to a UI, never a provider response or request parameters.
        return [
            {
                "id": k,
                "provider": row["provider"],
                "name": row["name"],
                "tasks": list(row["tasks"]),
                "modes": list(self.added.get(k, ())),
                "added": k in self.added,
                "available": k not in self.missing,
            }
            for k, row in self.rows.items()
        ]

    def set_model(self, key, modes):
        if not isinstance(key, str) or key not in self.rows:
            raise ValueError("Choose a model in the catalog.")
        selected = _selection(self.rows[key], modes)
        rows, added, missing = self.rows.copy(), self.added.copy(), self.missing.copy()
        if selected:
            if key in missing:
                raise ValueError("This model is no longer available.")
            added[key] = selected
        else:
            added.pop(key, None)
            if key in missing:
                missing.remove(key)
                del rows[key]
        self._save(rows, added, missing)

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
        self._save(rows, self.added, missing)

    def require(self, key, task):
        if (
            not isinstance(key, str)
            or key in self.missing
            or task not in self.added.get(key, ())
            or task not in self.rows[key]["tasks"]
        ):
            raise ValueError(
                "Add this model for the current operation in Manage models."
            )
        return self.rows[key]
