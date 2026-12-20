# SPDX-License-Identifier: Apache-2.0
"""Opt-in cloud switches for the native Engine panel. A provider's key is typed into a masked box beside it and
saved in Roodini's key store at once; the box is emptied before the key is sent on."""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import messagebox

from . import ui

NOTICE = ("Cloud models you add, and Automatic if you allow it, can send prompts to enabled providers. "
          "Charges may apply.")
HOW = (
    "Choose which cloud models appear under Manage models. Cloud jobs require one result "
    "and default settings. Select and manually chosen local models stay on your engine. "
    "Anthropic helps choose a method using text only. OpenRouter can advise or render. "
    "Other providers render images."
)
AUTOMATIC = "Let Automatic use paid services"
AUTOMATIC_NOTE = "When off, Automatic stays on your computers. Cloud models you pick still work."
IMAGES = "Allow sending the image and mask"
IMAGE_NOTE = "For eligible edits, removals and outpainting, the provider may see the entire picture."
ERROR = "Could not update cloud settings. Check the key and wait for any active job."


def _switch(parent, label, action, width=ui.CW):
    button = ui.Checkbox(parent, label, width=width)
    help_text = {
        "Cloud services": "Use configured online services. Charges may apply.",
        AUTOMATIC: AUTOMATIC_NOTE,
        IMAGES: IMAGE_NOTE,
    }
    ui.tip(button, help_text.get(label, f"Include {label} when cloud services are on and a key is configured."))
    button.configure(takefocus=True)

    def change(_event):
        action(not button.get())
        return "break"

    button.bind("<Button-1>", change)
    button.bind("<space>", change)
    return button


def _button(parent, label, command):
    button = ui.Button(parent, label, command)
    ui.tip(
        button,
        {
            "Set up…": "Choose providers, manage keys and allow or block image uploads.",
            "Forget": "Remove this provider's key from Roodini's key store.",
            "Save": "Save the key you typed in Roodini's key store. It replaces a saved one.",
        }[label],
    )
    button.configure(takefocus=True)
    button.bind("<Return>", lambda _event: command())
    button.bind("<space>", lambda _event: command())
    return button


def key_words(entry):
    """Saved or not, and the last four characters at most."""
    if entry.get("configured"):
        return f"Saved · ends {entry['hint']}" if entry.get("hint") else "Saved"
    return "Not saved"


def summary(data):
    count = sum(p["configured"] and p["enabled"] for p in data["providers"].values())
    if not data["enabled"]:
        return "Off. Automatic uses your existing engines."
    if not count:
        return "On. Set up a provider with an API key to use it."
    images = "Image uploads allowed." if data["allow_images"] else "Image uploads off."
    automatic = "" if data.get("allow_automatic") else " Automatic stays on your computers."
    return f"{count} provider{'s' if count != 1 else ''} configured. {images}{automatic}"


class CloudView(tk.Frame):
    def __init__(self, parent, service):
        super().__init__(parent, bg=ui.BG, bd=0, highlightthickness=0)
        self.service = service
        self.data = None
        self.next_check = 0.0
        row = ui.frame(self)
        row.pack(fill="x")
        self.enabled = _switch(row, "Cloud services", lambda v: self.save({"enabled": v}), width=202)
        self.enabled.pack(side="left")
        _button(row, "Set up…", self.toggle).pack(side="right")
        self.status = ui.small(self)
        self.status.pack(anchor="w", pady=(2, 0))
        ui.small(self, NOTICE).pack(anchor="w", pady=(4, 0))
        self.options = ui.frame(self)
        ui.small(self.options, HOW).pack(anchor="w")
        self.allow_automatic = _switch(self.options, AUTOMATIC, lambda v: self.save({"allow_automatic": v}))
        self.allow_automatic.pack(anchor="w")
        ui.small(self.options, AUTOMATIC_NOTE).pack(anchor="w")
        self.allow_images = _switch(self.options, IMAGES, lambda v: self.save({"allow_images": v}))
        self.allow_images.pack(anchor="w")
        ui.small(self.options, IMAGE_NOTE).pack(anchor="w")
        self.providers = ui.frame(self.options)
        self.providers.pack(fill="x", pady=(8, 0))
        self.storage = ui.small(self.options)
        self.storage.pack(anchor="w", pady=(8, 0))
        ui.divider(self).pack(fill="x", pady=(10, 0))
        self.refresh(force=True)

    def toggle(self):
        if self.options.winfo_manager():
            self.options.pack_forget()
            return
        self.refresh(force=True)
        if self.data is not None:
            self.options.pack(fill="x", pady=(8, 0), before=self.pack_slaves()[-1])

    def refresh(self, force=False):
        if not force and (not self.winfo_ismapped() or time.monotonic() < self.next_check):
            return
        self.next_check = time.monotonic() + 3
        try:
            data = self.service.cloud_status()
        except (AttributeError, OSError, RuntimeError, ValueError):
            data = None
        if not isinstance(data, dict):
            self.status.configure(text="Cloud settings unavailable.", fg=ui.BAD)
        elif data != self.data:
            self.show(data)

    def save(self, changes):
        try:
            data = self.service.configure_cloud(changes)
        except Exception:  # noqa: BLE001 - service errors may contain sensitive material
            self.refresh(force=True)
            self.status.configure(text=ERROR, fg=ui.BAD)
            return
        self.show(data)

    def show(self, data):
        self.data = data
        self.enabled.set(data["enabled"])
        self.status.configure(text=summary(data), fg=ui.OK if data["enabled"] else ui.DIM)
        self.allow_images.set(data["allow_images"])
        self.allow_automatic.set(data.get("allow_automatic", False))
        for child in self.providers.winfo_children():
            child.destroy()
        if data.get("notice"):  # the one-time import of the old variables, while it still matters
            ui.small(self.providers, data["notice"], fg=ui.OK).pack(anchor="w", pady=(0, 4))
        for provider, entry in data["providers"].items():
            self.provider_row(provider, entry, data["can_save"])
        storage = data.get("storage") or ""
        if data["can_save"]:
            storage += " Changes save immediately. Check each provider you want to use."
        self.storage.configure(text=storage.strip())

    def provider_row(self, provider, entry, can_save):
        name = entry["name"]
        row = ui.frame(self.providers)
        row.pack(fill="x", pady=(4, 0))
        switch = _switch(row, name, lambda v: self.change(provider, enabled=v), width=145)
        switch.set(entry["enabled"])
        switch.pack(side="left")
        ui.small(row, key_words(entry), wrap=150).pack(side="right")
        if can_save:
            keys = ui.frame(self.providers)
            keys.pack(fill="x", pady=(2, 0), padx=(26, 0))
            forget = _button(keys, "Forget", lambda: self.forget(provider, name))
            save = _button(keys, "Save", lambda: self.save_key(provider, field))
            field = ui.Field(keys, ui.CW - 26 - 12 - save.w - forget.w, "API key", secret=True,
                             on_enter=lambda: self.save_key(provider, field))
            field.pack(side="left")
            save.pack(side="left", padx=(6, 0))
            if entry["configured"]:
                forget.pack(side="left", padx=(6, 0))
        if entry.get("sends"):  # what this provider is sent, where it differs from the others
            ui.small(self.providers, entry["sends"]).pack(anchor="w", padx=(26, 0))

    def change(self, provider, **changes):
        self.save({"providers": {provider: changes}})

    def save_key(self, provider, field):
        """Empty the masked box first, then save what it held (nothing when it held only spaces)."""
        value = field.get().strip()
        field.set("")
        if value:
            self.change(provider, key=value)

    def forget(self, provider, name):
        if messagebox.askyesno(
            "Cloud services", f"Forget the saved {name} API key?", parent=self.winfo_toplevel(), default="no"
        ):
            self.change(provider, clear=True)
