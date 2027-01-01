# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Shared fields and actions for the movable PhotoCraft toolbars."""

import sys
import tkinter as tk
from tkinter import ttk

from . import engine_link, scale, ui
from .canvas_strip import BG, DARK, DIM, DISABLED, FACE, HOVER, LINE, MINT, SLACK, TEXT, WARN, moved  # noqa: F401
from .howto import hint
from .scale import px
from .tips import (
    KEEP_FIRST,
    NO_PICTURE,
    NOT_ANSWERING,
    NOT_CONNECTED,
    TOGGLE_KEYS,
    WAIT_CONNECTION,
    WAIT_EDITOR,
    WAIT_JOB,
)

FIELD = "#0e171c"
ACTIVE = "#244a44"
PLACEHOLDER = DISABLED  # the grey example text in an empty box
FOCUS = TEXT  # the frame around the control that has the keyboard, on every ground
GRIP, GRIP_NEAR = "#6d818b", DIM  # of a scroll bar; and with the pointer on it
PERSISTENT_PANELS = ("engine", "models", "layout", "cloud")


def blocked(service, pc=None, pending=False):
    """Why the tools cannot act now, in the artist's words, or "" when nothing stands in the way."""
    if service.busy():
        name = engine_link.connecting(service)
        return WAIT_CONNECTION.format(name=name) if name else WAIT_JOB
    if service.layers:
        return KEEP_FIRST
    if pending:
        return WAIT_EDITOR
    if pc is None:
        return ""
    if not pc.get("connected"):
        return NOT_CONNECTED
    if pc.get("waiting"):
        return NOT_ANSWERING
    return "" if pc.get("documentKey") else NO_PICTURE


def rim():
    """The width of Tk's own frame around a button, in screen pixels; it takes its room from around the words. Windows
    leaves it out, whatever its width: there ``frame_focus`` draws it."""
    return 1 if sys.platform == "win32" else max(2, px(2))


def frame_focus(widget, beside=0):
    """On Windows Tk shows the button that has the keyboard with a line of dots as thin as a hair. A frame around it that
    is seen without a magnifier, as on the bars: at the edge of a dark face, and a little outside of a bright one, where the
    card's own dark lies between them. ``beside``: so far out at the sides."""
    if sys.platform != "win32":
        return
    root, sides = widget._root(), []

    def hide(_event=None):
        while sides:
            sides.pop().destroy()

    def show(_event=None):
        getattr(root, "_roodini_frame", hide)()  # the last one: never two at a time, whatever Tk has told that one
        root._roodini_frame = hide
        hide()
        bright = widget.cget("bg") == MINT and str(widget.cget("state")) != "disabled"
        thick = max(2, px(2))
        far, on = (px(2) + thick, widget.master) if bright else (0, widget.master)
        while bright and isinstance(on, tk.Frame) and isinstance(on.master, tk.Frame):
            on = on.master  # the row of the button ends right at it, and would cut the frame off
        wide = beside + far
        for where in (dict(y=-far, x=-wide, relwidth=1, width=2 * wide, height=thick),
                      dict(rely=1, y=far, anchor="sw", x=-wide, relwidth=1, width=2 * wide, height=thick),
                      dict(x=-wide, y=-far, relheight=1, height=2 * far, width=thick),
                      dict(relx=1, x=wide, anchor="ne", y=-far, relheight=1, height=2 * far, width=thick)):
            side = tk.Frame(on, bg=FOCUS, bd=0)
            side.place(in_=widget, bordermode="outside", **where)
            side.lift()
            sides.append(side)

    widget.frame_again = lambda: show() if sides else None  # it has another face now (enable)
    widget.bind("<FocusIn>", show, add="+")
    widget.bind("<FocusOut>", hide, add="+")
    widget.bind("<Destroy>", hide, add="+")


def frame_card(window):
    """The same around a whole card, while the keyboard is on it and on none of its controls: a job's card, where Enter must press
    nothing. Returns what takes it away; the next frame does so as well."""
    root, thick = window._root(), max(2, px(2))
    getattr(root, "_roodini_frame", lambda: None)()
    sides = [tk.Frame(window, bg=FOCUS, bd=0) for _ in range(4)]
    for side, where in zip(sides, (dict(relwidth=1, height=thick), dict(rely=1, anchor="sw", relwidth=1, height=thick),
                                   dict(relheight=1, width=thick), dict(relx=1, anchor="ne", relheight=1, width=thick)), strict=True):
        side.place(bordermode="outside", **where)
        side.lift()

    def hide():
        while sides:
            sides.pop().destroy()

    root._roodini_frame = hide
    return hide


def spaced(pack):
    """Pack options with their padding in design pixels turned into screen pixels (scale.px): every card's spacing
    passes through here (frame, and the controls' _place)."""
    return {key: px(value) if key in ("padx", "pady", "ipadx", "ipady") else value for key, value in pack.items()}


def frame(parent, **pack):
    row = tk.Frame(parent, bg=BG, bd=0)
    row.pack(**spaced({"fill": "x", **pack}))
    return row


def _place(widget, pack):
    widget.pack(**spaced({"side": "left", "padx": 3, **pack}))
    return widget


def label(parent, text, *, color=TEXT, bold=False, small=False, **pack):
    f = ui.fonts(parent)
    font = (f.small_bold if bold else f.small) if small else (f.bold if bold else f.body)
    return _place(tk.Label(parent, text=text, fg=color, bg=parent["bg"], bd=0, font=font,
                           padx=0, pady=0, anchor="w"), pack)


class _AquaButton(tk.Button):
    """Keep the Canvas button interface and use a themed, colorable face on Aqua.

    A classic Aqua button ignores background but honors foreground. A dark window
    alone still gives a white bezel. Use a local ttk style without changing the
    user's or the rest of the interpreter's theme.
    """

    def __init__(self, parent, *, text, command, bg, fg, font, enabled):
        self.face = {"bg": bg, "fg": fg, "font": font, "padx": px(11 if text else 7), "pady": px(6), "anchor": "center"}
        self.styles = ttk.Style(parent._root())
        tk.Widget.__init__(self, parent, "ttk::button", {
            "text": text, "command": command, "cursor": "hand2", "takefocus": True,
            "state": "normal" if enabled else "disabled", "style": self._style(),
        })

    def _style(self):
        style = self.styles
        bg, fg, font = self.face["bg"], self.face["fg"], self.face["font"]
        x, y = self.face["padx"], self.face["pady"]
        key = (bg, fg, str(font), x, y, self.face["anchor"])
        cache = getattr(style.master, "_roodini_styles", None)
        if cache is None:
            cache = style.master._roodini_styles = {}
        if key in cache:
            return cache[key][0]
        # The Aqua border element can leave the face unpainted even when the
        # correct colors are in the style. Stretch a tiny solid tile instead.
        name = f"{len(cache)}.Roodini.TButton"
        element = f"Roodini.face{len(cache)}"
        hover = "#b2f8e9" if bg == MINT else HOVER

        def tile(color, ring=None):
            face = tk.PhotoImage(master=style.master, width=7, height=7)
            face.put(ring or color, to=(0, 0, 7, 7))
            if ring:
                face.put(color, to=(1, 1, 6, 6))
            return face

        tiles = (tile(bg), tile(FIELD), tile(bg, TEXT if bg == MINT else MINT), tile(hover))
        style.element_create(element, "image", tiles[0], ("disabled", tiles[1]), ("focus", tiles[2]),
                             ("active", tiles[3]), border=1, sticky="nsew")
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]}),
        ]})])
        style.configure(name, background=bg, foreground=fg, font=font, padding=(x, y), anchor=self.face["anchor"],
                        width=0, relief="flat")
        style.map(name, foreground=[("disabled", DISABLED), ("pressed", fg), ("active", fg)])
        cache[key] = name, tiles  # Tk images must stay alive with their style.
        return name

    def configure(self, cnf=None, **options):
        if isinstance(cnf, dict):
            options = {**cnf, **options}
            cnf = None
        if not options:
            return super().configure(cnf)
        options.pop("relief", None)  # Card drag cleanup restores the classic flat relief.
        if "justify" in options and "justify" not in self.keys():
            # Tk 8.6 lacks ttk::button -justify. The style still sets the anchor.
            options.pop("justify")
        changes = {k: options.pop(k) for k in self.face if k in options}
        if changes:
            self.face.update(changes)
            options["style"] = self._style()
        if options:
            return super().configure(cnf, **options)
        return None

    config = configure

    def cget(self, key):
        if key in self.face:
            return self.face[key]
        value = super().cget(key)
        return str(value) if key == "state" else value

    __getitem__ = cget


class _Button(tk.Button):
    """A classic Tk button that looks switched off when it is.

    Tk keeps a disabled button's background and picture, so a mint main action stayed bright with faint
    grey text. Off, a main action turns dark grey as on the drawn toolbars, and an icon turns grey with
    its label. ``cget("bg")`` still answers the button's own colour.
    """

    def __init__(self, parent, *, dim, **options):
        self.face, self.dim, self.icons = options["bg"], dim, None
        # Tk screens a switched-off picture with dots of the colour the button had when it was made.
        # Make it with the dark face, so the dots never bring back the bright one.
        super().__init__(parent, **dict(options, bg=FACE if dim else self.face))
        # A card drag switches the held button off for a moment. Settle its face after the release.
        self.bind("<ButtonRelease-1>", lambda _e: self._root().after_idle(self._paint), add="+")
        self._paint()

    def _held(self):
        try:
            return str(self.tk.call("set", "::tk::Priv(buttonWindow)")) == str(self)
        except tk.TclError:
            return False

    def _paint(self):
        if not self.winfo_exists():
            return
        off = str(super().cget("state")) == "disabled" and not self._held()
        face = {"background": FACE if off and self.dim else self.face}
        if self.icons:
            face["image"] = self.icons[off]
        super().configure(**face)

    def configure(self, cnf=None, **options):
        if isinstance(cnf, dict):
            options, cnf = {**cnf, **options}, None
        if not options:
            return super().configure(cnf)
        if "image" in options:
            self.icons = None  # the caller's own picture replaces the icon
        repaint = "state" in options or "image" in options
        for key in ("bg", "background"):
            if key in options:
                self.face = options.pop(key)
                repaint = True
        result = super().configure(**options) if options else None
        if repaint:
            self._paint()
        return result

    config = configure

    def cget(self, key):
        return self.face if key in ("bg", "background") else super().cget(key)

    __getitem__ = cget


def button(parent, text, command, *, tone="", icon="", enabled=True, **pack):
    f = ui.fonts(parent)
    bg, fg = {"": (FACE, TEXT), "flat": (parent["bg"], DIM), "go": (MINT, DARK),
              "active": (ACTIVE, MINT)}[tone]
    font = f.bold if tone in ("active", "go") else f.body
    if sys.platform == "darwin":
        b = _AquaButton(parent, text=text, command=command, bg=bg, fg=fg, font=font, enabled=enabled)
    else:
        options = dict(text=text, command=command, bg=bg, fg=fg, relief="flat",
                       activebackground="#b2f8e9" if tone == "go" else HOVER,
                       activeforeground=fg, disabledforeground=DISABLED, highlightthickness=rim(),
                       highlightbackground=parent["bg"], highlightcolor=FOCUS, bd=0,
                       padx=px(11 if text else 7) + 1 - rim(), pady=px(6) + 1 - rim(), cursor="hand2", takefocus=1,
                       font=font,
                       state="normal" if enabled else "disabled")
        # A bright face or a picture must change when the button is switched off. Others keep Tk's own.
        dim = tone in ("go", "active")
        b = _Button(parent, dim=dim, **options) if dim or icon else tk.Button(parent, **options)
    if icon:
        b.symbol = image = ui.icon(icon, fg, px(16), bg)
        if isinstance(b, _AquaButton):
            # Aqua draws a switched-off button dark. Its icon must not keep a bright square.
            b.symbol_off = ui.icon(icon, DISABLED, px(16), FIELD)
            image = (b.symbol, "disabled", b.symbol_off)
        b.configure(image=image, compound="left", text=("  " + text) if text else "")
        if isinstance(b, _Button):
            b.icons = b.symbol, ui.icon(icon, DISABLED, px(16), FACE if b.dim else bg)
            b._paint()
        if not text:
            if isinstance(b, _AquaButton):
                b.configure(padx=px(7), pady=px(7))
            else:
                b.configure(width=px(31) + 2 - 2 * rim(), height=px(31) + 2 - 2 * rim())
    ui.enter_presses(b)
    frame_focus(b)
    return _place(b, pack)


def symbol_button(parent, text, command, **options):
    """A one-character button with a pixel-sized target and normal Tk key handling."""
    b = button(parent, text, command, **options)
    # Tk sizes text-only buttons in characters and adds substantial padding on Aqua.
    # A transparent image under the glyph switches width and height to pixels.
    if isinstance(b, _AquaButton):
        b.symbol = tk.PhotoImage(master=b, width=px(24), height=px(26))
        b.configure(image=b.symbol, compound="center", padx=0, pady=0)
    else:
        b.symbol = tk.PhotoImage(master=b, width=1, height=1)
        b.configure(image=b.symbol, compound="center", width=px(24) + 2 - 2 * rim(), height=px(26) + 2 - 2 * rim(),
                    padx=0, pady=0)
    return b


def enable(widget, on, reason="", explain=None):
    """Switch a card control on or off. Off, it says why: in its tooltip, after what it is for, and, with ``explain``,
    when clicked.

    Call it after ``ui.tip``. The control's usual tooltip returns once it is on again.
    """
    if not hasattr(widget, "why"):
        _reasons(widget, explain)
    widget.why = "" if on else reason
    if (str(widget.cget("state")) == "disabled") == on:
        widget.configure(state="normal" if on else "disabled")
        again = getattr(widget, "frame_again", None)
        if again is not None:
            again()


def _reasons(widget, explain):
    usual = getattr(widget, "tip_text", "")
    widget.why, widget.why_press = "", None

    def off():
        return bool(widget.why) and str(widget.cget("state")) == "disabled"

    def tip(event):
        about = usual(event) if callable(usual) else usual
        return ui.tip_off(about, widget.why) if off() else about

    def press(event):
        widget.why_press = (event.x_root, event.y_root) if event.num == 1 else None

    def release(event, dx=0, dy=0):
        start, widget.why_press = widget.why_press, None
        x, y = event.x + dx, event.y + dy
        inside = 0 <= x < widget.winfo_width() and 0 <= y < widget.winfo_height()
        if explain and start and inside and not moved(start, (event.x_root, event.y_root)) and off():
            # After the card has seen the release, so the notice is placed at once.
            widget._root().after_idle(explain, widget.why)

    ui.tip(widget, tip)
    widget.bind("<ButtonPress>", press, add="+")
    widget.bind("<ButtonRelease-1>", release, add="+")
    hint = getattr(widget, "placeholder", None)  # an empty box's example text covers most of it: a click there too
    if hint is not None:
        hint.bind("<ButtonPress-1>", press, add="+")  # beside its own <Button-1>, which a <ButtonPress> would lose to
        hint.bind("<ButtonRelease-1>", lambda event: release(event, hint.winfo_x(), hint.winfo_y()), add="+")


def menu_heading(menu, label, font=None):
    """A line of a list that only says something: what the lines below it are, or why there are none. Windows draws a switched-off line
    twice, a pixel apart, and on a dark ground that is a blur (Tk's way, no option stops it). So there it is an ordinary line in the quiet
    colour, which does nothing."""
    if sys.platform != "win32":
        menu.add_command(label=label, state="disabled")
        return
    menu.add_command(label=label, foreground=DIM, activeforeground=DIM, activebackground=BG, **({"font": font} if font else {}))


def _by_keys(button):
    """Whether somebody works without a mouse now (Workspace._on_keys)."""
    asked = getattr(button._root(), "_roodini_by_keys", None)
    return bool(asked is not None and asked())


def _bright(menu):
    """The line the keyboard is on as bright as the frame on the bars, not a shade of the ground. In the lists that open from it, too."""
    menu.configure(activebackground=MINT, activeforeground=DARK)
    for child in menu.winfo_children():
        if isinstance(child, tk.Menu):
            _bright(child)


def _down(times):
    """Windows opens a menu with no line marked, and nobody sees where the keyboard is. It takes these presses once it is open."""
    import ctypes

    thread = ctypes.windll.kernel32.GetCurrentThreadId()
    for _ in range(times):
        ctypes.windll.user32.PostThreadMessageW(thread, 0x0100, 0x28, 0)  # WM_KEYDOWN, VK_DOWN


def _in_use(menu):
    """The line with the dot, counted as the arrow keys go: they pass over the rules between the lines. None where no line has it."""
    at, end = 0, menu.index("end")
    for i in range(0 if end is None else end + 1):
        kind = menu.type(i)
        if kind == "radiobutton" and str(menu.getvar(str(menu.entrycget(i, "variable")))) == str(menu.entrycget(i, "value")):
            return at
        at += kind != "separator"
    return None


def popup(button, menu, *, offset=None, at=None):
    """Keep native menu commands alive through Windows' deferred dispatch. ``at``: the line that is in use now, where the keyboard
    begins; the one with the dot when nothing is said. A menu without one opens with no line marked: a second Enter, or one that is held
    down, would take whatever stands first in it."""
    def dispose(_event=None):
        # A choice can replace the entire card. Let the root own the cleanup.
        menu._root().after_idle(lambda: menu.winfo_exists() and menu.destroy())

    if _by_keys(button):
        _bright(menu)
        at = _in_use(menu) if at is None else at
        if sys.platform == "win32" and at is not None:
            _down(1 + at)
    try:
        dx, dy = offset if offset is not None else (0, button.winfo_height())
        menu.tk_popup(button.winfo_rootx() + dx, button.winfo_rooty() + dy)
    finally:
        if menu.winfo_exists():
            if menu.winfo_ismapped():
                # X11 posts asynchronously. Tk needs its grab to dismiss on an outside click.
                menu.bind("<Unmap>", dispose, add="+")
            else:
                menu.grab_release()
                dispose()


def entry(parent, variable, *, width=16, placeholder="", **pack):
    e = tk.Entry(parent, textvariable=variable, width=width, fg=TEXT, bg=FIELD,
                 insertbackground=MINT, selectbackground=ACTIVE, selectforeground=TEXT,
                 disabledbackground=FIELD, disabledforeground=DISABLED,  # Tk's own are white
                 highlightthickness=1, highlightbackground=LINE, highlightcolor=MINT,
                 relief="flat", bd=px(5), font=ui.fonts(parent).body)
    if placeholder:
        _placeholder(e, variable, placeholder)
    return _place(e, pack)


# Bind tags of a number field, just before and just after Tk's own Entry bindings. Bindings of the
# field itself, such as a tooltip's, stay as they are.
NUMBER_TAGS = ("RoodiniNumberPress", "RoodiniNumber")


def _number_press(event):
    # Note the focus before Tk's own click binding moves it here. A disabled field takes no focus.
    field = event.widget
    try:
        focused = field.focus_get() is field
    except (KeyError, tk.TclError):  # The focus is in a window tkinter does not track.
        focused = False
    arrived = getattr(field, "number_arrived", False)
    field.number_click = str(field["state"]) != "disabled" and (arrived or not focused) and _selects_now(field)


def _selects_now(field):
    """Whether the field's text is selected when the keyboard comes to it: a number's always (``select_on_click``)."""
    when = getattr(field, "select_when", None)
    return when is None or bool(when())


def _number_paste(event):
    """A paste replaces the selected value. Tk's Entry already does so on Windows and macOS; on X11 it pastes
    beside the selection, which turned 8 and a pasted 200 into 8200 in a field the click had selected."""
    field = event.widget
    try:
        if field.selection_present():
            field.delete("sel.first", "sel.last")
    except tk.TclError:
        pass


def _number_select(event):
    field = event.widget
    if getattr(field, "number_click", False):
        field.number_click = False
        field.selection_range(0, "end")
        field.icursor("end")


def _number_focus(event):
    field = event.widget
    field.number_arrived = True
    field._root().after_idle(_number_settled, field)
    if getattr(field, "select_when", None) is not None and _selects_now(field):
        field.selection_range(0, "end")  # the keyboard came without a click: the toolbar's Select


def _number_settled(field):
    field.number_arrived = False


def _number_closed(event):
    variable, trace = getattr(event.widget, "number_trace", (None, None))
    if variable is not None:
        try:
            variable.trace_remove("write", trace)
        except tk.TclError:
            pass


def number(parent, variable, *, width=6, **pack):
    """A field for a number. A click or Tab into it selects the value, so typing replaces it.

    Tk already selects the text on Tab. A click into a field without focus selects it here, including
    a click that brings its window forward, where Windows gives the field focus just before the click.
    A click into the focused field still places the cursor. A value that is fully selected stays fully
    selected when a step, preset or drag changes it.
    """
    field, size = None, 0

    def written(*_):
        # Added before the field's own trace, so this runs once the field shows the new text.
        nonlocal size
        if field is None or not field.winfo_exists():
            return
        old, size = size, len(field.get())
        if size > old and field.selection_present() and (
                field.index("sel.first"), field.index("sel.last")) == (0, old):
            field.selection_range(0, "end")
            field.icursor("end")

    trace = variable.trace_add("write", written)
    field = entry(parent, variable, width=width, **pack)
    size = len(field.get())
    field.number_trace = variable, trace
    select_on_click(field)
    return field


def select_on_click(field, when=None):
    """A click into ``field`` without focus selects its text, so typing replaces it (``number``). With ``when``, only
    while it answers yes, and then also when the keyboard comes to the field without a click."""
    field.select_when = when
    field.number_click = field.number_arrived = False
    tags = field.bindtags()
    at = tags.index(field.winfo_class())
    field.bindtags((*tags[:at], NUMBER_TAGS[0], tags[at], NUMBER_TAGS[1], *tags[at + 1:]))
    root = field._root()
    if not root.bind_class(NUMBER_TAGS[1], "<ButtonPress-1>"):
        root.bind_class(NUMBER_TAGS[0], "<ButtonPress-1>", _number_press)
        root.bind_class(NUMBER_TAGS[0], "<FocusIn>", _number_focus)
        root.bind_class(NUMBER_TAGS[0], "<Destroy>", _number_closed)
        root.bind_class(NUMBER_TAGS[1], "<ButtonPress-1>", _number_select)
        root.bind_class(NUMBER_TAGS[0], "<<Paste>>", _number_paste)


# The prompt box's height in lines: two, growing with the text to eight. Longer text scrolls inside the box.
PROMPT_LINES = (2, 8)
# Every edit of a prompt box passes through this Tcl procedure, Tk's own bindings and undo included: it runs the
# real widget command, and after a change tells Python, which copies the text into the box's variable. A Tcl error
# stays a Tcl error (a Python callback that raised would surface later, in the main loop).
_PROXY = "::roodini::prompt_proxy"
_PROXY_BODY = """namespace eval ::roodini {}
proc ::roodini::prompt_proxy {real notify op args} {
    set result [$real $op {*}$args]
    if {$op in {insert delete replace edit}} {$notify}
    return $result
}"""


class PromptText(tk.Text):
    """The prompt on the Generate and Edit cards: a box of two lines that grows to eight with the text.

    Its text is always the value of ``variable`` (a draft in ``Workspace.drafts``), both ways: History, Recent and
    the job read and set the variable as before. Enter calls ``on_enter`` and never adds a line; Shift+Enter does.
    Up on the first line and Down on the last call ``on_recall(step)`` (1 for earlier prompts). Ctrl+Z and Ctrl+Y
    undo and redo (Cmd on a Mac), and a right-click opens the box's own menu: Cut, Copy, Paste and Select all.
    ``on_lines(count)`` hears when the box grows or shrinks, so its card can be measured again.
    """

    def __init__(self, parent, variable, *, width=40, lines=PROMPT_LINES, on_enter=None, on_recall=None,
                 on_lines=None):
        super().__init__(parent, width=width, height=lines[0], wrap="word", undo=True, autoseparators=True,
                         maxundo=0, fg=TEXT, bg=FIELD, insertbackground=MINT, selectbackground=ACTIVE,
                         selectforeground=TEXT, inactiveselectbackground=ACTIVE, highlightthickness=1,
                         highlightbackground=LINE, highlightcolor=MINT, relief="flat", bd=px(5), padx=0, pady=px(2),
                         font=ui.fonts(parent).body)
        self.variable, self.lines = variable, lines
        self.on_enter, self.on_recall, self.on_lines = on_enter, on_recall, on_lines
        self._writing = False
        value = variable.get()
        if value:
            super().insert("1.0", value)
        self.edit_reset()  # the first Ctrl+Z never empties a box that opened with a draft
        self.mark_set("insert", "end-1c")
        tcl = self.tk
        if not tcl.call("info", "commands", _PROXY):
            tcl.eval(_PROXY_BODY)
        self._real = self._w + "_text"
        notify = self.register(self._changed)
        tcl.call("rename", self._w, self._real)
        tcl.call("interp", "alias", "", self._w, "", _PROXY, self._real, notify)
        self._trace = variable.trace_add("write", self._from_variable)
        self.bind("<Destroy>", self._gone, add="+")
        self.bind("<Configure>", self.fit, add="+")
        for key in ("<Return>", "<KP_Enter>"):
            self.bind(key, self._enter)
        for key in ("<Shift-Return>", "<Shift-KP_Enter>"):
            self.bind(key, self._newline)
        self.bind("<Up>", lambda event: self._arrow(event, 1))
        self.bind("<Down>", lambda event: self._arrow(event, -1))
        self.bind("<Tab>", self._next)
        self.bind("<Shift-Tab>", self._previous)
        system = tcl.call("tk", "windowingsystem")
        if system == "x11":
            self.bind("<ISO_Left_Tab>", self._previous)
        command = "Command" if system == "aqua" else "Control"
        for letter in "zZ":
            self.bind(f"<{command}-Key-{letter}>", self._undo_key)
        for letter in "yY":
            self.bind(f"<{command}-Key-{letter}>", lambda _event: self.redo())
        if system != "aqua":  # Cmd+A already selects all on a Mac
            for letter in "aA":
                self.bind(f"<Control-Key-{letter}>", lambda _event: self.select_all())
        self.bind("<<ContextMenu>>", self.menu)
        self.fit()

    # The value, as an Entry gives it: ``get()`` is the whole text without Tk's closing newline.
    def get(self, index1=None, index2=None):
        if index1 is None:
            return super().get("1.0", "end-1c")
        return super().get(index1, index2)

    def set(self, value):
        """Put ``value`` in the box, as History does: through its variable."""
        self.variable.set(value)

    def icursor(self, index):
        """Put the text cursor at ``index``: "end", a count of characters, or a Text index."""
        self.mark_set("insert", "end-1c" if index == "end" else f"1.0+{index}c" if isinstance(index, int) else index)

    def cursor_to_end(self):
        """The cursor after the last letter, and the box scrolled so that it shows."""
        self.mark_set("insert", "end-1c")
        self.see("insert")

    def edit_state(self):
        """What a rebuild of the card must keep: the text, the cursor, the selected text and the scroll."""
        selection = self.tag_ranges("sel")
        return (self.get(), self.index("insert"), tuple(str(i) for i in selection), self.yview()[0])

    def restore(self, state):
        _value, cursor, selection, top = state
        self.mark_set("insert", cursor)
        if selection:
            self.tag_add("sel", *selection)
        self.yview_moveto(top)

    def _gone(self, event):
        if event.widget is not self:
            return
        try:
            self.variable.trace_remove("write", self._trace)
        except (tk.TclError, ValueError):
            pass
        try:
            self.tk.call("rename", self._w, "")  # the alias; Tk removes the real widget command itself
        except tk.TclError:
            pass

    def _changed(self):
        """After every edit: the variable takes the text (unless the text came from the variable)."""
        if not self._writing:
            value = self.get()
            if self.variable.get() != value:
                self._writing = True
                try:
                    self.variable.set(value)
                finally:
                    self._writing = False
        self.fit()

    def _from_variable(self, *_):
        """The variable was set by code (History, Recent, Up): the box shows it, as one step Ctrl+Z takes back."""
        if self._writing:
            return
        try:
            value = self.variable.get()
            if value == self.get():
                return
        except tk.TclError:
            return
        self._writing = True
        try:
            self.configure(autoseparators=False)
            self.edit_separator()
            self.delete("1.0", "end")
            self.insert("1.0", value)
            self.edit_separator()
        finally:
            self.configure(autoseparators=True)
            self._writing = False
        self.cursor_to_end()
        self.fit()

    def line_count(self):
        """How many lines the text takes in the box. Before the box has its width, a guess from its width in
        characters."""
        try:
            if self.winfo_width() > 1:
                return int(self.tk.call(self._real, "count", "-update", "-displaylines", "1.0", "end") or 1)
        except (tk.TclError, ValueError):
            pass
        room = max(1, int(self.cget("width")))
        return sum(max(1, -(-len(line) // room)) for line in self.get().split("\n"))

    def fit(self, _event=None):
        """Three lines at least and eight at most, as many as the text needs."""
        low, high = self.lines
        try:
            want = max(low, min(high, self.line_count()))
            if want == int(self.cget("height")):
                return
            self.configure(height=want)
        except tk.TclError:
            return
        if self.on_lines is not None:
            self.on_lines(want)

    def _enter(self, _event=None):
        if self.on_enter is not None and ui.enter_counts(self):
            self.on_enter()
        return "break"

    def _newline(self, _event=None):
        try:
            self.tk.call("tk::TextInsert", self._w, "\n")
        except tk.TclError:
            self.insert("insert", "\n")
        self.see("insert")
        return "break"

    def _arrow(self, event, step):
        # Shift or Ctrl with an arrow selects or moves as usual.
        if self.on_recall is None or getattr(event, "state", 0) & 0x5:
            return None
        edge = (self.compare("insert display linestart", "<=", "1.0") if step > 0
                else self.compare("insert display lineend", ">=", "end-1c"))
        if not edge:
            return None
        self.on_recall(step)
        return "break"

    def _next(self, _event=None):
        self.tk_focusNext().focus_set()
        return "break"

    def _previous(self, _event=None):
        self.tk_focusPrev().focus_set()
        return "break"

    def _undo_key(self, event):
        return self.redo() if getattr(event, "state", 0) & 0x1 else self.undo()

    def undo(self):
        try:
            self.edit_undo()
        except tk.TclError:  # nothing to undo
            pass
        return "break"

    def redo(self):
        try:
            self.edit_redo()
        except tk.TclError:
            pass
        return "break"

    def copy(self):
        if not self.tag_ranges("sel"):
            return False
        text = self.get("sel.first", "sel.last")
        self.clipboard_clear()
        self.clipboard_append(text)
        return True

    def cut(self):
        if self.copy():
            self.edit_separator()
            self.delete("sel.first", "sel.last")
            self.edit_separator()

    def paste(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:  # nothing, or no text, on the clipboard
            return
        if not text:
            return
        self.edit_separator()
        if self.tag_ranges("sel"):
            self.delete("sel.first", "sel.last")
        self.insert("insert", text)
        self.edit_separator()
        self.see("insert")

    def select_all(self):
        self.tag_add("sel", "1.0", "end-1c")
        self.mark_set("insert", "end-1c")
        self.see("insert")
        return "break"

    def menu(self, event=None):
        """The box's own right-click menu, never the card's Reset position menu."""
        aqua = self.tk.call("tk", "windowingsystem") == "aqua"
        keys = "⌘" if aqua else "Ctrl+"
        selected = bool(self.tag_ranges("sel"))
        menu = tk.Menu(self, tearoff=False, background=BG, foreground=TEXT, activebackground=ACTIVE,
                       activeforeground=MINT, disabledforeground=DISABLED, font=ui.fonts(self).body)
        for label, key, command, on in (("Cut", "X", self.cut, selected), ("Copy", "C", self.copy, selected),
                                        ("Paste", "V", self.paste, True)):
            menu.add_command(label=label, accelerator=keys + key, command=command,
                             state="normal" if on else "disabled")
        menu.add_separator()
        menu.add_command(label="Select all", accelerator=keys + "A", command=self.select_all,
                         state="normal" if self.get() else "disabled")
        self.focus_set()
        x, y = getattr(event, "x_root", None), getattr(event, "y_root", None)
        if not isinstance(x, int) or not isinstance(y, int):
            x, y = self.winfo_rootx() + 12, self.winfo_rooty() + 12
        popup(self, menu, offset=(x - self.winfo_rootx(), y - self.winfo_rooty()))
        return "break"


def prompt_box(parent, variable, *, width=40, placeholder="", on_enter=None, on_recall=None, on_lines=None,
               **pack):
    """A ``PromptText`` with grey example text while it is empty, packed like ``entry``."""
    box = PromptText(parent, variable, width=width, on_enter=on_enter, on_recall=on_recall, on_lines=on_lines)
    if placeholder:
        _placeholder(box, variable, placeholder)
    return _place(box, pack)


def edit_state(field):
    """What a card rebuild keeps of a text field: its value, cursor, selection and scroll (``restore_edit_state``)."""
    if isinstance(field, PromptText):
        return field.edit_state()
    cursor, anchor, left = (field.index(i) for i in ("insert", "anchor", "@0"))
    selection = (field.index("sel.first"), field.index("sel.last")) if field.selection_present() else None
    return field.get(), cursor, anchor, left, selection


def restore_edit_state(field, state):
    if isinstance(field, PromptText):
        field.restore(state)
        return
    _value, cursor, anchor, left, selection = state
    field.icursor(cursor)
    field.selection_from(anchor)
    if selection:
        field.selection_range(*selection)
    field.xview(left)


def cursor_to_end(field):
    """The cursor at the end of a text field, scrolled into view: a long draft shows its end, a short one its
    start."""
    if isinstance(field, PromptText):
        field.cursor_to_end()
    else:
        field.icursor("end")
        field.xview_moveto(1.0)


def _placeholder(field, variable, text):
    """Grey example text in an empty box. It is drawn over the box and is never part of its value.

    ``text`` may also be several examples, longest first: the box shows the first that fits it whole, and cuts the
    last one only when none does. A small card, another font or screen scale then still shows a whole example.
    ``field.other_examples`` puts others in their place.
    """
    examples = (text,) if isinstance(text, str) else tuple(text)
    font = ui.fonts(field).body
    hint = tk.Label(field, text=examples[0], fg=PLACEHOLDER, bg=field["bg"], font=font, bd=0, padx=0, pady=0,
                    anchor="w", cursor="xterm")
    hint.no_drag = True  # A press puts the cursor in the box. It never moves the card.
    hint.examples = examples
    field.placeholder = hint
    if isinstance(field, tk.Text):  # a box of several lines: the example sits on its first line
        inset = int(field["bd"]) + int(field["highlightthickness"])
        spot = {"x": inset, "y": inset + int(field["pady"]), "anchor": "nw", "relwidth": 1, "width": -2 * inset}
    else:
        spot = {"x": px(2), "rely": 0.5, "anchor": "w", "relwidth": 1, "width": -px(2)}

    def fit(_event=None):
        # The inner width, less a little room at the start, where the text cursor blinks.
        room = field.winfo_width() - 2 * (int(field["bd"]) + int(field["highlightthickness"])) - px(4)
        if room <= 0:
            hint.configure(text=examples[0])
            return
        whole = next((example for example in examples if font.measure(example) <= room), None)
        hint.configure(text=whole if whole is not None else ui.ellipsize(examples[-1], font, room))

    def other(new):
        nonlocal examples
        if tuple(new) != examples and hint.winfo_exists():
            examples = hint.examples = tuple(new)
            fit()

    field.other_examples = other

    def show(*_):
        # The variable, not the box: a value set by code reaches the box after this trace.
        if not hint.winfo_exists():
            return
        if variable.get():
            hint.place_forget()
        elif not hint.winfo_manager():
            hint.place(**spot)

    def type_here(_event):
        field.focus_set()
        field.icursor("end")

    def pass_on(name):
        # A middle-click paste or a right-click menu belongs to the box, never to the card behind it.
        def handler(event):
            field.event_generate(name, x=event.x + hint.winfo_x(), y=event.y + hint.winfo_y(),
                                 rootx=event.x_root, rooty=event.y_root)
            return "break"
        return handler

    watch = variable.trace_add("write", show)

    def forget(_event):
        try:
            variable.trace_remove("write", watch)
        except (tk.TclError, ValueError):
            pass

    hint.bind("<Destroy>", forget, add="+")
    hint.bind("<ButtonPress-1>", type_here, add="+")
    for name in ("<<PasteSelection>>", "<<ContextMenu>>"):
        hint.bind(name, pass_on(name))
    field.bind("<Configure>", fit, add="+")
    show()


def prompt_tip(field, hint=""):
    """Show the full draft when clipped. The shared tooltip wraps and positions it. A prompt box shows lines of its
    own, so only text scrolled out of it counts as clipped there."""
    def current(_event):
        text = field.get()
        if isinstance(field, tk.Text):
            clipped = tuple(field.yview()) != (0.0, 1.0)
        else:
            clipped = "\n" in text or field.xview() != (0.0, 1.0)
        if text and clipped:
            return text
        return hint() if callable(hint) else hint

    ui.tip(field, current)


def check(parent, text, variable, command=None, **pack):
    b = tk.Checkbutton(parent, text=text, variable=variable, command=command, font=ui.fonts(parent).body,
                       fg=TEXT, bg=parent["bg"], activebackground=parent["bg"], activeforeground=MINT,
                       selectcolor=FIELD, cursor="hand2", highlightthickness=0, bd=0, pady=px(4))
    ui.enter_presses(b)
    if sys.platform != "darwin" and scale.SCALE > 1.0:
        # Tk's own box stays as small as it is, whatever size the letters have. This is the one of the Remove bar.
        b.box = tuple(ui.tick(on, px(14), parent["bg"], fill, line)
                      for on, fill, line in ((False, FIELD, DIM), (True, MINT, MINT), (None, FIELD, MINT)))
        b.configure(indicatoron=False, image=b.box[0], selectimage=b.box[1], tristateimage=b.box[2], compound="left", text="  " + text,
                    relief="flat", offrelief="flat", overrelief="flat", selectcolor=parent["bg"])
    if sys.platform == "darwin":
        b.configure(takefocus=1, highlightthickness=1, highlightbackground=parent["bg"], highlightcolor=MINT)
        return _place(b, pack)
    if sys.platform == "win32":
        frame_focus(b, beside=px(3))
        return _place(b, pack)
    b.configure(highlightthickness=rim(), highlightbackground=parent["bg"], highlightcolor=FOCUS, pady=px(4) - rim())
    left = pack.get("padx", 3)
    if isinstance(left, int) and left >= 2:  # the frame takes its room from the space around the switch
        pack["padx"] = left - 2
    return _place(b, pack)


def slider():
    """How thick a tk.Scale and its handle are: Tk's own figures, in the interface's size."""
    return {"width": px(15), "sliderlength": px(30)}


class Steps(tk.Canvas):
    """A slider with a few places, 0 to ``last``, whose dots get smaller to the right. A click or a drag takes the
    nearest place, Left and Right the next one, and so does the wheel after a click, until the pointer leaves: a wheel that
    only passes over it is meant for something else. ``command`` is called after the artist has moved it."""

    def __init__(self, parent, variable, last, command=None, *, wide=150, **pack):
        super().__init__(parent, width=px(wide), height=px(24), bg=parent["bg"], bd=0, highlightthickness=1,
                         highlightbackground=parent["bg"], highlightcolor=MINT, cursor="hand2", takefocus=1)
        self.variable, self.last, self.command = variable, last, command
        self._clicked = False  # and the pointer has not left it since. The bar never takes the keyboard from PhotoCraft
        self.bind("<Leave>", self._left, add="+")
        for key, step in (("<Left>", -1), ("<Right>", 1)):  # Up and Down lead off it (Card._arrow_key)
            self.bind(key, lambda _event, step=step: self.move(self.at + step))
        self.bind("<Home>", lambda _event: self.move(0))
        self.bind("<End>", lambda _event: self.move(self.last))
        self.bind("<MouseWheel>", lambda event: self._wheel(1 if event.delta > 0 else -1))
        for key, step in (("<Button-4>", 1), ("<Button-5>", -1)):  # the wheel on Linux
            self.bind(key, lambda _event, step=step: self._wheel(step))
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Configure>", self._paint)
        ui.follow(self, variable, self._paint)
        _place(self, pack)

    @property
    def at(self):
        value = self.variable.get()
        return min(self.last, max(0, value)) if type(value) is int else 0

    def _x(self, place):
        """Where on the canvas a place lies."""
        end = px(10)
        return end + (self.winfo_width() - 2 * end) * place / self.last

    def move(self, place):
        place = min(self.last, max(0, place))
        if place != self.at:
            self.variable.set(place)
            if self.command is not None:
                self.command()
        return "break"

    def _wheel(self, step):
        return self.move(self.at + step) if self._clicked else None

    def _left(self, _event):
        self._clicked = False

    def _press(self, event):
        self._clicked = True
        self.focus_set()
        return self._drag(event)

    def _drag(self, event):
        return self.move(min(range(self.last + 1), key=lambda place: abs(self._x(place) - event.x)))

    def _paint(self, *_event):
        self.delete("all")
        middle, here = self.winfo_height() // 2, self._x(self.at)
        self.create_line(self._x(0), middle, self._x(self.last), middle, fill=LINE, width=px(3))
        self.create_line(self._x(0), middle, here, middle, fill=MINT, width=px(3))
        for place in range(self.last + 1):
            r = px(5) - round(px(3) * place / self.last)
            colour = MINT if place <= self.at else LINE
            self.create_oval(self._x(place) - r, middle - r, self._x(place) + r, middle + r, fill=colour, outline=colour)
        r = px(7)
        self.create_oval(here - r, middle - r, here + r, middle + r, fill=TEXT, outline=MINT, width=px(2))


class ScrollBar(tk.Canvas):
    """A scroll bar in the colours of the cards: Windows draws Tk's own white, whatever colours it is given. Drag it, or
    click beside its grip for a page. ``command`` and ``set`` are those of a tk.Scrollbar."""

    def __init__(self, parent, *, orient, command, width):
        self.flat, self.command = orient == "horizontal", command
        self.span, self.grip, self.near = (0.0, 1.0), None, False
        super().__init__(parent, bg=BG, bd=0, highlightthickness=0, takefocus=0,
                         **{"height" if self.flat else "width": width, "width" if self.flat else "height": 1})
        self.no_drag = True  # a press on it never moves the card
        for sequence, act in (("<Configure>", self._paint), ("<ButtonPress-1>", self._press), ("<B1-Motion>", self._drag),
                              ("<ButtonRelease-1>", self._let_go), ("<Enter>", lambda _e: self._over(True)),
                              ("<Leave>", lambda _e: self._over(False))):
            self.bind(sequence, act)

    def set(self, first, last):
        self.span = float(first), float(last)
        self._paint()

    def get(self):
        return self.span

    def _room(self):
        return max(1, self.winfo_width() if self.flat else self.winfo_height())

    def _ends(self):
        """Where the grip begins and ends: never so short that a hand would miss it."""
        room, (first, last) = self._room(), self.span
        length = min(room, max(px(28), (last - first) * room))
        free = 1 - (last - first)
        start = first / free * (room - length) if free > 0 else 0
        return start, start + length

    def _paint(self, *_event):
        self.delete("all")
        start, end = self._ends()
        across = self.winfo_height() if self.flat else self.winfo_width()
        inset = px(2)
        size = round(end - start) - 2 * inset, across - 2 * inset
        if min(size) <= 0:
            return
        wide, high = size if self.flat else size[::-1]
        self.image = ui.rrect(wide, high, min(size) / 2, GRIP_NEAR if self.near or self.grip is not None else GRIP, BG)
        x, y = (round(start) + inset, inset) if self.flat else (inset, round(start) + inset)
        self.create_image(x, y, image=self.image, anchor="nw")

    def _over(self, near):
        self.near = near
        self._paint()

    def _press(self, event):
        at, (start, end) = event.x if self.flat else event.y, self._ends()
        if start <= at < end:
            self.grip = at - start
            self._paint()
        else:
            self.command("scroll", -1 if at < start else 1, "pages")

    def _drag(self, event):
        if self.grip is None:
            return
        room, (start, end) = self._room(), self._ends()
        free = room - (end - start)
        if free > 0:
            first, last = self.span
            place = ((event.x if self.flat else event.y) - self.grip) / free
            self.command("moveto", max(0.0, min(1.0, place)) * (1 - (last - first)))

    def _let_go(self, _event):
        self.grip = None
        self._paint()


def line(parent):
    rule = tk.Frame(parent, height=max(1, px(1)), bg=LINE)
    rule.pack(fill="x", padx=px(12), pady=px(4))
    return rule


KEEP_OPEN = "Keep open when switching tools"  # a panel's pin in its right-click menu (Workspace.keep_choice)
KEEP_MENU = "Keep open after choosing"


def keep_open(card):
    """The words of the right-click menu's pin for ``card``, or "" when it has none. The pin was a small diamond in
    the card's title; it is in the menu now, next to Reset position."""
    name = getattr(card, "name", "").removeprefix("panel:")
    if not hasattr(card, "pin_toggle"):
        return ""
    return KEEP_OPEN if name in PERSISTENT_PANELS else KEEP_MENU if name in ("method", "view") else ""


def grip(card, parent):
    """The left end of a job's card, which stands in the place of the whole toolbar meanwhile: the dots, and the kangaroo
    that hides Roodini when it is clicked. Pulled by either, the card moves, as the toolbar does."""
    label(parent, "⠿", color=DIM)
    joey = tk.Label(parent, image=ui.app_icon(px(22), parent["bg"]), bg=parent["bg"], bd=0, cursor="hand2")
    joey.pack(side="left", padx=px((3, 5)))
    joey.steady = True  # a shaky click on him is still one (Card.motion)
    ui.tip(joey, hint("bar.name", keys=TOGGLE_KEYS))

    def let_go(_event):
        if card.press is not None and not getattr(card, "dragged", False):
            card.ws.fold()

    joey.bind("<ButtonRelease-1>", let_go)
    return joey


def header(card, title):
    head = heading(card.body, title, card.close)
    card.heading = head  # its cross comes last for the keyboard (Card.first)
    # A card that scrolls shows it all again above what it shows (canvas_card.Card): the title, the cross, what else is there.
    card.titled, card.in_title = title, []
    return head


def in_title(card, add):
    """Something more beside the title of ``card``: ``add`` makes it there, and again beside the title that stays while the
    card scrolls. What it has made."""
    card.in_title.append(add)
    return add(card.heading)


def heading(parent, title, close):
    """The dots, the title and the cross of a card, with the line under them."""
    head = frame(parent, padx=9, pady=(6, 0))
    label(head, "⠿", color=DIM)
    label(head, title, bold=True)
    button(head, "", close, icon="close", tone="flat", side="right")
    line(parent)
    return head
