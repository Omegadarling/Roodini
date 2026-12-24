# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Scrolling, responsive inventory shared by installed, downloadable and cloud models."""

from __future__ import annotations

import tkinter as tk

from . import canvas_widgets as cw
from . import howto, ui
from .scale import px

# Why an arrow under the list is off.
AT_THE_TOP = "This is the top of the list."
AT_THE_END = "This is the end of the list."


def model_label(parent, text, font, **style):
    """Fit a name or description to the room left by its row's buttons."""
    label = cw.label(parent, text, side="top", fill="x", anchor="w", **style)

    def fit(event):
        clipped = ui.ellipsize(text, font, event.width)
        if label.cget("text") != clipped:
            label.configure(text=clipped)

    label.bind("<Configure>", fit)
    return label


class ModelList:
    """Keep the search and footer fixed. Reuse live row widgets throughout a resize."""

    def __init__(self, card, body):
        card.model_list = self
        self.card = card
        self.width = 0
        box = cw.frame(body, fill="both", expand=True)
        self.canvas = view = tk.Canvas(box, bg=cw.BG, width=1, height=px(116), bd=0, highlightthickness=0,
                                       yscrollincrement=1, takefocus=True)
        self.scroll = tk.Scrollbar(box, orient="vertical", command=view.yview, width=px(12))
        self.scroll.pack(side="right", fill="y")
        view.pack(side="left", fill="both", expand=True)
        self.content = tk.Frame(view, bg=cw.BG, bd=0)
        self.item = view.create_window(0, 0, anchor="nw", window=self.content)
        self.cells = []
        self.entries = {}
        self.placeholder = None
        self.columns = 1
        self.anchor = None
        self.content.columnconfigure(0, weight=1, uniform="models")
        self.content.bind("<Configure>", self._region)
        view.bind("<Configure>", self._resize)
        for key, delta in (("<Prior>", -1), ("<Next>", 1)):
            view.bind(key, lambda _, direction=delta: self.page(direction))
        view.bind("<Home>", lambda _: view.yview_moveto(0))
        view.bind("<End>", lambda _: view.yview_moveto(1))

    def navigation(self, parent):
        self.back = cw.button(parent, "‹", lambda: self.page(-1), tone="flat")
        self.counter = cw.label(parent, "", small=True, color=cw.DIM)
        self.more = cw.button(parent, "›", lambda: self.page(1), tone="flat")
        ui.tip(self.back, howto.hint("models.before"))
        ui.tip(self.more, howto.hint("models.after"))
        self.canvas.configure(yscrollcommand=self._position)

    def _position(self, first, last):
        self.scroll.set(first, last)
        cw.enable(self.back, float(first) > 0, AT_THE_TOP)
        cw.enable(self.more, float(last) < 1, AT_THE_END)

    def _region(self, event):
        self.canvas.configure(scrollregion=(0, 0, event.width, event.height))

        if self.anchor is not None:
            offset, height = self.anchor
            if event.height == height:
                self.anchor = None
                self.canvas.yview_moveto(offset / height)

    def _resize(self, event):
        # The viewport, header and footer follow the grip live. Reflow the
        # expensive native controls once on release instead of on every pixel.
        if not getattr(self.card, "press", None):
            self.fit_width()

    def fit_width(self):
        width = self.canvas.winfo_width()
        if self.width == width:
            return
        self.width = width
        self.canvas.itemconfigure(self.item, width=width)
        # Allow room for per-mode checkboxes and download actions in each column.
        columns = max(1, width // px(408))
        if columns == self.columns:
            return
        # Keep the first visible model in view when the number of columns changes.
        y = self.canvas.canvasy(0)
        if y > 0 and self.cells:
            first = next((i for i, cell in enumerate(self.cells) if cell.winfo_y() + cell.winfo_height() > y), 0)
            heights = [max(cell.winfo_reqheight() for cell in self.cells[i:i + columns])
                       for i in range(0, len(self.cells), columns)]
            self.anchor = sum(heights[:first // columns]), sum(heights)
            # Tk may defer sizing a canvas item entirely outside its viewport.
            self.canvas.yview_moveto(0)
        for col in range(max(columns, self.columns)):
            self.content.columnconfigure(col, weight=int(col < columns), uniform="models" if col < columns else "")
        self.columns = columns
        self._arrange()

    def _arrange(self):
        for index, cell in enumerate(self.cells):
            row, col = divmod(index, self.columns)
            cell.grid(row=row, column=col, sticky="new", padx=px(5) if self.columns > 1 else 0)

    def invalidate(self, model_id):
        # A failed save must restore the real checkbox state even if the data didn't change.
        if model_id in self.entries:
            self.entries[model_id][2].destroy()
            del self.entries[model_id]

    def populate(self, rows, render, *, reset=False, scope=None, empty="", hint=None):
        self.anchor = None
        if reset:
            self.canvas.yview_moveto(0)
        # Keep the unchanged rows while searching, adding or hiding a model.
        # A large catalog can otherwise replace hundreds of Tk widgets per keystroke.
        previous, self.entries = self.entries, {}
        cells = []
        for row in rows:
            key = row["id"]
            old = previous.pop(key, None)
            if old and old[0] == row and old[1] == scope:
                cell = old[2]
            else:
                if old:
                    old[2].destroy()
                cell = tk.Frame(self.content, bg=cw.BG, bd=0)
                render(cell, row)
            cells.append(cell)
            self.entries[key] = (row, scope, cell)
        for _, _, child in previous.values():
            child.destroy()
        if self.placeholder is not None:
            self.placeholder.destroy()
            self.placeholder = None
        if not rows:
            # A placeholder lets the scroll region shrink after a filter returns no matches.
            self.placeholder = cw.frame(self.content)
            if empty:
                hint(self.placeholder, empty)
        if cells != self.cells:
            self.cells = cells
            self._arrange()
        self.counter.configure(text=str(len(rows)) + (" model" if len(rows) == 1 else " models"))

    def page(self, delta):
        self.canvas.yview_scroll(delta, "pages")
        return "break"

    def wheel(self, event):
        delta = event.delta
        if delta:
            steps = delta // 120 if abs(delta) >= 120 else (1 if delta > 0 else -1)
            self.canvas.yview_scroll(-steps * 56, "units")
        return "break"
