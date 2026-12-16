# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Keyboard-capable owned windows for the Canvas tools. No input layer over the image."""

import tkinter as tk

from . import ui
from .canvas_strip import BG, DIM, LINE, moved


class Card:
    """A floating group with a measured content area and a draggable frame."""

    def __init__(self, ws, name, build):
        self.ws, self.name, self.bar = ws, name, ws.bar
        self.window = w = tk.Toplevel(ws.bar.root, bg=LINE)
        w.withdraw()
        title = name.removeprefix("panel:")
        title = {"engine": "Computer", "fill": "Edit", "refine": "Refine selection"}.get(title, title.title())
        w.title("OpenFill · " + title)
        if isinstance(getattr(self.bar, "mac_menu", None), tk.Menu):
            w.configure(menu=self.bar.mac_menu)
        if w.tk.call("tk", "windowingsystem") == "aqua":
            # Native buttons use the window's appearance even on a dark Tk frame.
            try:
                w.attributes("-appearance", "dark")
            except tk.TclError:
                pass
        w.resizable(False, False)
        ui.make_borderless(w)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.point = self.press = self.cleanup = self.refresh = None
        self.attached = None
        self.pinned = bool(self.bar.prefs.get("canvasPin_" + name, False))
        self.size = None
        self.closed = False
        self.viewport = view = tk.Canvas(w, bg=BG, bd=0, highlightthickness=0, width=1, height=1)
        view.pack(padx=1, pady=1, fill="both", expand=True)
        self.body = tk.Frame(view, bg=BG, bd=0)
        self.item = view.create_window(0, 0, anchor="nw", window=self.body)
        self.vertical = tk.Scrollbar(w, orient="vertical", command=view.yview, width=11)
        self.horizontal = tk.Scrollbar(w, orient="horizontal", command=view.xview, width=11)
        view.configure(yscrollcommand=self.vertical.set, xscrollcommand=self.horizontal.set)
        # Binding to the toplevel includes descendants, even dynamically inserted rows.
        w.bind("<ButtonPress-1>", self.down, add="+")
        w.bind("<B1-Motion>", self.motion, add="+")
        w.bind("<ButtonRelease-1>", self.up, add="+")
        w.bind("<<ContextMenu>>", self.reset, add="+")
        w.bind("<MouseWheel>", self.wheel, add="+")
        w.bind("<Escape>", lambda _: self.close(), add="+")
        try:
            self.refresh = build(self)
        except Exception:
            self.destroy()
            raise

    def pin_toggle(self):
        self.pinned = not self.pinned
        self.bar.prefs["canvasPin_" + self.name] = self.pinned
        self.bar._save_prefs()
        self.pin_button.configure(text="◆" if self.pinned else "◇")

    def close(self):
        if self.ws.side is self:
            self.ws.panel(None)
        elif self.ws.toast is self:
            self.ws.notice("")
        else:
            self.ws.fold()

    def destroy(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.cleanup:
                self.cleanup()
        finally:
            self.window.destroy()

    def measure(self):
        # The scrollbars are only needed if a user resizes below the compact layout.
        self.body.update_idletasks()
        return self._fit()

    def _fit(self, preferred=None, footer=0):
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        max_w, max_h = max(80, self.ws.width - 12), max(80, self.ws.height - 16 - footer)
        v = 13 if height + 2 > max_h else 0
        h = 13 if width + v + 2 > max_w else 0
        if height + h + 2 > max_h:
            v = 13
        if preferred:
            width = max(width, min(max_w, preferred[0]) - v - 2)
            height = max(height, min(max_h, preferred[1] - footer) - h - 2)
        ww, hh = min(width + v + 2, max_w), min(height + h + 2, max_h)
        size = ww, hh + footer
        measured = width, height, size
        if measured != getattr(self, "measured", None):
            self.measured = measured
            self.size = size
            if preferred:
                self.viewport.itemconfigure(self.item, width=width, height=height)
            self.viewport.configure(scrollregion=(0, 0, width, height))
            self.viewport.pack_configure(padx=(1, 1 + v), pady=(1, 1 + h + footer))
            if v:
                self.vertical.place(x=ww - v - 1, y=1, width=v, height=hh - h - 2)
            else:
                self.vertical.place_forget()
            if h:
                self.horizontal.place(x=1, y=hh - h - 1, height=h, width=ww - v - 2)
            else:
                self.horizontal.place_forget()
        return size

    def place(self, point):
        self.point = point
        w, h = self.size
        self.window.geometry(f"{w}x{h}+{point[0]}+{point[1]}")

    def show(self, point):
        new = self.point is None
        self.place(point)
        tether = self.bar.tether
        if self.bar.tied and self.attached != tether.hwnd:
            if not tether.attach(self.window):
                raise RuntimeError("PhotoCraft is unavailable")
            self.window.attributes("-topmost", False)
            self.attached = tether.hwnd
        elif not self.bar.tied:
            self.window.attributes("-topmost", True)
        if new:
            self.window.deiconify()
            self.window.lift()

    def wheel(self, event):
        if self.vertical.winfo_manager() and event.delta:
            self.viewport.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"
        return None

    def reset(self, event):
        if isinstance(event.widget, (tk.Frame, tk.Label, tk.Button)):
            self.ws.reset(self.name, all_bars=bool(event.state & 1))

    def down(self, event):
        hit = event.widget
        if not self.point or not isinstance(hit, (tk.Label, tk.Frame, tk.Button, tk.Checkbutton)):
            return
        if getattr(hit, "no_drag", False):
            return
        self.press = (event.x_root, event.y_root), self.point, hit
        self.dragged = False
        self.window.lift()

    def motion(self, event):
        if not self.press:
            return
        (x, y), start, hit = self.press
        if self.dragged or moved((x, y), (event.x_root, event.y_root)):
            if not self.dragged and isinstance(hit, (tk.Button, tk.Checkbutton)):
                # Suppress the native button class's release action, including after
                # returning to the original coordinates. Restore the state on release.
                self.before = hit["state"]
                hit.configure(state="disabled")
            self.dragged = True
            self.ws.drag(self, (start[0] + event.x_root - x, start[1] + event.y_root - y))

    def cancel_drag(self):
        """Release temporary button state even if hiding swallows the mouse-up."""
        if not self.press:
            return False
        _, _, hit = self.press
        self.press = None
        moved_card, self.dragged = self.dragged, False
        if moved_card and isinstance(hit, (tk.Button, tk.Checkbutton)) and hit.winfo_exists():
            hit.configure(state=self.before, relief="flat")
        return moved_card

    def up(self, event):
        if self.cancel_drag():
            self.ws.pin(self)


class ModelsCard(Card):
    """Resize the model manager without rebuilding its search field or model list."""

    GRIP_HEIGHT = 19

    @staticmethod
    def saved_size(prefs):
        pair = prefs.get("canvasModelsSize")
        if isinstance(pair, list) and len(pair) == 2 and all(type(n) is int and n > 0 for n in pair):
            return tuple(pair)
        return None

    def __init__(self, ws, name, build):
        super().__init__(ws, name, build)
        self.grips = {}
        # The default position is near the right edge. A left grip lets the window
        # grow into the canvas without first moving the whole panel.
        footer = tk.Frame(self.window, bg=BG, bd=0)
        footer.place(x=1, rely=1, y=-1, anchor="sw", relwidth=1, width=-2, height=self.GRIP_HEIGHT)
        for direction, edge in [(-1, "left"), (1, "right")]:
            grip = tk.Canvas(footer, bg=BG, width=24, bd=0, highlightthickness=0)
            try:
                grip.configure(cursor=f"bottom_{edge}_corner")
            except tk.TclError:
                # Some Tk builds do not provide diagonal resize cursors.
                grip.configure(cursor="arrow")
            grip.pack(side=edge, fill="y")
            self.grips[direction] = grip
            x = 21 if direction > 0 else 3
            for offset in (4, 8, 12):
                grip.create_line(x - direction * offset, 15, x, 15 - offset, width=2, fill=DIM)
            ui.tip(grip, "Drag either bottom corner to resize Manage models.")
        if self.window.tk.call("tk", "windowingsystem") == "x11":
            self.window.bind("<Button-4>", self.wheel, add="+")
            self.window.bind("<Button-5>", self.wheel, add="+")

    def wheel(self, event):
        num = getattr(event, "num", None)
        if num in (4, 5):
            event.delta = 120 if num == 4 else -120
        listing = getattr(self, "model_list", None)
        if listing:
            # On a very short display the outer panel can scroll too. Keep the
            # list itself scrollable when the pointer is over one of its rows.
            widget = getattr(event, "widget", None)
            while widget and widget is not listing.canvas:
                widget = getattr(widget, "master", None)
            if widget is listing.canvas or not self.vertical.winfo_manager():
                return listing.wheel(event)
        return super().wheel(event)

    def measure(self):
        self.body.update_idletasks()
        preferred = self.ws.models_size or (520, min(950, round(self.ws.height * 0.84)))
        return self._resize(*preferred)

    def _resize(self, width, height):
        return self._fit((max(430, width), max(440, height)), self.GRIP_HEIGHT)

    def down(self, event):
        if not self.point or event.widget not in self.grips.values():
            return super().down(event)
        self.press = (event.x_root, event.y_root), self.point, event.widget
        self.original_size = self.size
        self.dragged = False
        self.window.lift()

    def motion(self, event):
        if not self.press or self.press[2] not in self.grips.values():
            return super().motion(event)
        origin, (x, y), grip = self.press
        if not self.dragged and not moved(origin, (event.x_root, event.y_root)):
            return
        self.dragged = True
        left = grip is self.grips[-1]
        dx, dy = event.x_root - origin[0], event.y_root - origin[1]
        w, h = self.original_size
        self._resize(w - dx if left else w + dx, h + dy)
        self.ws.drag(self, (x + w - self.size[0] if left else x, y))

    def up(self, event):
        if self.press and self.press[2] in self.grips.values() and self.dragged:
            # The normal pin operation saves the new position and size together.
            self.ws.models_size = self.size
        super().up(event)
        listing = getattr(self, "model_list", None)
        if listing and not self.closed:
            listing.fit_width()
