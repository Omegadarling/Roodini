# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Movable computer, cloud, model inventory and reconnect cards."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from types import SimpleNamespace

from roodini.backend import BackendError, BackendUnavailable
from roodini.catalog import LEAVES
from roodini.config import (
    FIBO_CONTEXT_MODES,
    FIBO_EDIT_MODES,
    validate_generation_settings,
)
from roodini.sources import server_address

from . import canvas_cloud, canvas_start, engine_link, names, outcome, ui
from . import canvas_widgets as cw
from .canvas_model_list import ModelList, model_label
from .canvas_pictures import Pictures
from .engine_link import connecting
from .engine_routes import MODES, mode_for
from .howto import hint
from .later import Reading
from .modelinfo import model_detail
from .panels import SETTINGS, visibility_key, visibility_row, visibility_scope
from .scale import px

WARNING = "#ffbd86"
# Settings > Generation (round 4 #30): which runs its settings reach, and the ones that reach none.
GENERATION_SHARED = ("Only Edit with a model you pick uses these. Automatic, Generate, Expand and Remove use their own "
                     "settings.")
EVERY_TOOL = "Computer for every tool"  # the computer menu's and Computer card's heading while one computer runs all tools
FEATHER_UNUSED = "The models on this computer do not use Auto-feather."
FIBO_ONLY = "For FIBO models only:"
CHECK_WAIT = 10.0  # a check waits this long for a canvas read to end before it says Roodini is busy
GENERIC = "Could not connect. Check the computer and try again."
BUSY_TEXT = "Roodini is busy with the picture. Try again in a moment. Still using {name}."
# What the reconnect card says a stopped job left behind, by tool.
JOB_LINES = {
    "remove": "Remove stopped. Nothing was changed, and your selection is still there.",
    "select": "Select stopped. Nothing was changed, and your selection is still there.",
    "fill": "Edit stopped. Nothing was changed, and your prompt is still there.",
    "expand": "Expand stopped. Nothing was changed, and your prompt is still there.",
    "generate": "Generate stopped. Nothing was changed, and your prompt is still there.",
}
AUTOMATIC = "Let Automatic use paid services"
FILTERS = {"All tools": None, "Generate": "txt2img", "Edit": "fill", "Remove": "remove", "Expand": "expand",
           "Select": "select"}
# Manage models in Select on a computer whose models Roodini does not manage (Select's rows are its own engine's).
SELECT_ELSEWHERE = "Select runs on another computer. Add its model on that computer."
# Manage models' Installed tab with nothing in it, for every tool or for the filter's.
NONE_INSTALLED = "No models installed yet."
NONE_FOR_TOOL = "No models for {tool} are installed yet."
# What a company does, in the hint beside its name.
ROLES = {"openrouter": "Paints pictures, and helps Automatic choose.",
         "anthropic": "Paints nothing. It helps Automatic choose, and sees only your words.",
         "bananaapi": "Paints new pictures, from words only."}
PAINTS = "Paints pictures."
# One name for each thing (round 4 #29): a computer, never an engine or a server; "the AI engine" is only the program
# Roodini installs on this computer.
ADD_COMPUTER = "Add a computer"
SAVE_COMPUTER = "Save computer"
ADDED_BEFORE = "Added before"
ABOUT_NAME = ("That name ", "Use a name ")  # how the sentences about the name begin (sources.new_source)
NO_ADDRESS = "Roodini cannot use that address. It needs a name or number and the port, such as studio:8188."
SETUP_HERE = "AI engine settings"
OWN_TITLE = SETUP_HERE
STOP_ENGINE = "Stop the AI engine"
PRICES = "Charges may apply. The company sets them."  # beside the first tick, where one line has room
YOUR_COMPUTERS = "Your computers only"
ON_THIS_PORT = "local"  # sources.SOURCES: a ComfyUI of the person's own at its usual address on this computer
# Hints where the table's words are meant for another case (howto.HINTS).
CHECK_HERE = "Asks the AI engine on this computer whether it works."
STARTS_IT = " If it is off, Roodini starts it first."
STAYS_OFF = "Frees the graphics card now. Roodini does not start it again while the tick above is off."
ONLY_THIS_TOOL = "This tool then works on that one. The others stay where they are."
FOR_EDIT = "It then does the AI work for Edit and Expand."
INSTALLED_THERE = "The models {name} has."
AVAILABLE_THERE = "Roodini cannot get models for {name}. Add them there."
# Why a control is off now, in its hint.
SAVING = "Saving…"
FEATHER_FIRST = "Tick Auto-feather selection first."
CONTEXT_FIRST = "Choose Surrounding area under Image context first."
MATCH_FIRST = "Tick Match boundary colors first."
NO_KEY = "No key is saved."


def _hint(body, text, color=cw.DIM):
    label = cw.label(body, text, small=True, color=color, side="top", anchor="w", fill="x")
    label.configure(wraplength=px(352), justify="left", anchor="w")
    return label


def _enable(card, control, on, why=""):
    """Switch a control of ``card`` on or off. Off, its hint says why, and so does a click on it."""
    cw.enable(control, on, why, getattr(card.ws, "notice", None))


def _body(card, title, page=""):
    cw.header(card, title)
    body = cw.frame(card.body, padx=13, pady=(9, 13))
    # Give short messages and the tab strip consistent width without forcing height.
    tk.Frame(body, width=px(360), height=1, bg=cw.BG).pack()
    if page:
        tabs = cw.frame(body, pady=(0, 8))
        for key, name, about in (("engine", "Computer", "computer"), ("cloud", "Cloud services", "cloud"),
                                 ("models", "Models", "models")):
            ui.tip(cw.button(tabs, name, lambda k=key: card.ws.panel(k), expand=True, fill="x",
                             tone="active" if key == page else "flat", padx=1), hint("settings." + about))
    return body


def _short_label(text, font, width):
    """Keep distinguishing ports and suffixes visible on long server names."""
    if font.measure(text) <= width:
        return text
    end = text[-7:]
    return ui.ellipsize(text, font, width - font.measure(end)) + end


def _pick(parent, label, choices, select, now=None, **pack):
    """``now``: which of the values is in use; the list opens there for the keyboard."""
    def show():
        menu = tk.Menu(button, tearoff=False, bg=cw.BG, fg=cw.TEXT, activebackground=cw.FACE,
                       activeforeground=cw.MINT, font=button.cget("font"))
        font = ui.fonts(button).body
        for name, value in choices:
            menu.add_command(label=_short_label(name, font, px(340)), command=lambda v=value: select(v))
        values, used = [value for _name, value in choices], now() if now is not None else None
        cw.popup(button, menu, at=values.index(used) if used in values else None)

    button = cw.button(parent, label + "   ▾", show, enabled=bool(choices), **pack)
    return button


def computer_of(bar, mode=None):
    """The computer of the current tool (or of ``mode``), as the bars tell it (engine_link.Computer)."""
    tab = bar.tab.get()
    current = mode_for(tab) if tab in ("generate", "select", "fill", "remove", "expand", "txt2img") else "edit"
    mode = mode or current
    model = bar._model()
    cloud = canvas_cloud.provider_name(model) if mode != "select" and canvas_cloud.manual(model) else ""
    facts = bar.refresher.get() if mode == current else None
    return engine_link.tool_state(bar.service, mode, facts if isinstance(facts, dict) else None, cloud=cloud)


def unavailable(bar, computer=None):
    """Whether the current tool's computer does not answer, Select included, so the reconnect card applies. A cloud
    model picked by hand needs no computer, and Roodini's own engine is set up under Computer settings instead."""
    computer = computer or computer_of(bar)
    return computer.remote and computer.state == engine_link.NOT_ANSWERING


def _address(service, key):
    """The ComfyUI address of a computer menu entry, for its mark, or ""."""
    try:
        if key == "shared":
            settings = service.app.settings
            url = settings.url if settings.remote_fibo is True else ""
        else:
            url = getattr(service.routes.sources.get(key), "url", None)
            if url is None and isinstance(key, str) and key.startswith(("http://", "https://")):
                url = key
        return url if isinstance(url, str) else ""
    except Exception:  # noqa: BLE001 - a mark is never worth a broken menu
        return ""


def _marked(service, font, name, key, width):
    """A computer's name for a list, with what is known of it: "Studio · on", "Laptop · no answer"."""
    mark = engine_link.mark(_address(service, key))
    return _short_label(name, font, width - (font.measure(mark) if mark else 0)) + mark


def _own(service):
    """Whether the engine of this computer is the one Roodini has put here."""
    return service.app.settings.remote_fibo is False and engine_link.startable(service.app)


def _place(service, key):
    """Where the computer of a menu entry is (names.PLACES): Roodini's own engine and Select's local engine are on
    this computer; a saved computer is where its address is (an SSH connection reaches another computer)."""
    from .engine_routes import HELPER

    try:
        settings = service.app.settings
        if key == HELPER or (key in ("shared", "managed") and settings.remote_fibo is not True):
            return names.THIS_COMPUTER
        if key == "shared":
            key = settings.fibo_source
        source = service.routes.sources.get(key)
        url = getattr(source, "url", None)
        if url is None and isinstance(key, str) and key.startswith(("http://", "https://")):
            url = key
        return names.place_of(url, getattr(source, "ssh_alias", None))
    except Exception:  # noqa: BLE001 - a place is never worth a broken menu
        return names.NETWORK


def _computers(service, data):
    if "servers" in data:
        return [(row["name"], row["id"]) for row in data["servers"]]
    if service.app.settings.remote_fibo:
        registered = service.routes.sources
        return [(c["name"], c["id"]) for c in data["choices"] if c["id"] in registered]
    return []


def _shared(service, data):
    """Which of ``_computers`` works for every tool."""
    return data.get("sharedId", service.app.settings.fibo_source)


def _routes(data, mode):
    return [(c["name"], c["id"]) for c in data["choices"] if mode in c["modes"]]


def _connect(card, status, *, source=None, retry=False):
    """Run health checks off Tk. Checking never resubmits a pending operation."""
    bar = card.bar
    mode = mode_for(card.ws.mode)
    already = connecting(bar.service)
    if already:
        status.configure(text=f"Already connecting to {already}…", fg=cw.DIM)
        return
    if bar.service.busy():
        status.configure(text=cw.WAIT_JOB, fg=WARNING)
        return
    status.configure(text="Connecting…", fg=cw.DIM)

    def finish(found):
        if not status.winfo_exists():
            return
        if found.ok and retry:
            card.close()
            card.ws.notice(f"Connected to {names.inline(found.name)}.")
        else:
            text = f"Connected to {found.name}." if found.ok and found.remote else found.text
            status.configure(text=ui.ellipsize(" ".join(text.split()), bar.fonts.small, px(880)),
                             fg=cw.MINT if found.ok else WARNING)
            if found.detail:
                ui.tip(status, found.detail)  # the computer's own words, only on hover

    _check_computer(bar, mode, source, finish)


def _check_computer(bar, mode, source, finish):
    """Run the same non-blocking check for the toolbar menu and the cards. ``finish`` gets what came of it: ``ok``,
    the computer's ``name``, ``text`` to show (never a server's own error, which can hold private addresses),
    ``detail`` (the check's own words, for a tooltip) and ``answered`` (the check ran: a switch happened)."""
    from .service import Busy

    service = bar.service
    before = computer_of(bar, mode).name

    def run():
        ok, name, text, detail, answered, remote = False, before, GENERIC, "", False, False
        try:
            if source is not None:
                result = service.select_source(source, wait=CHECK_WAIT)
                ok, name, detail = bool(result["ok"]), str(result["name"]), str(result.get("detail") or "")
                app = service.app
            else:
                check = service.check_backend(mode, wait=CHECK_WAIT)
                ok, detail = bool(check.ok), str(getattr(check, "detail", "") or "")
                app = service.app_for(mode)
            answered = True
            link = engine_link.for_app(app)
            remote = link is not None
            if link is not None:
                name = name if source is not None else link.label  # a switch names the computer it switched to
                state = link.state()
                text = (engine_link.MODELS_UNREAD.format(name=name) if state == engine_link.READY
                        else link.sentence(engine_link.NOT_ANSWERING))
            else:  # the core's own words name GIMP's menus and an address
                text = (engine_link.OWN_SENTENCES[engine_link.READY] if ok
                        else outcome.explain(BackendUnavailable(detail), app=app).text)
        except Busy:
            text = BUSY_TEXT.format(name=before)
        except RuntimeError as err:
            text = str(err) if str(err).startswith("Wait for") else GENERIC  # the service's own guards, as they are
        except Exception:  # noqa: BLE001 - do not surface server exceptions containing private URLs
            text = GENERIC
        bar.refresher.wake.set()
        bar.call_soon(finish, SimpleNamespace(ok=ok, name=name, text=text, detail=detail, answered=answered,
                                              remote=remote))

    threading.Thread(target=run, name="Roodini connection check", daemon=True).start()


def engine_menu(ws, menu, choose):
    """Offer the active tool's computer, or the shared computer when routing is off."""
    bar, mode = ws.bar, mode_for(ws.mode)
    service = bar.service
    data = service.routes.describe()
    routed = data["enabled"]
    # "Remove computer" read as an action and "Shared computer" as one shared with others (live, round 4).
    scope = f"Computer for {mode.title()}" if routed else EVERY_TOOL
    model = bar._model() if mode != "select" else None
    cloud = f" · {canvas_cloud.provider_name(model)} stays selected" if canvas_cloud.manual(model) else ""
    now = computer_of(bar, mode)
    if canvas_start.in_menu(ws, now):
        menu.add_command(label=canvas_start.MENU, command=choose(lambda: canvas_start.open_setup(ws)))
    if unavailable(bar, now):
        menu.add_command(label="Reconnect…", command=choose(lambda: ws.panel("reconnect")))
    elif now.state == engine_link.NO_MODELS:  # an engine without a model for the tool: Manage models
        menu.add_command(label=canvas_start.GET_MODEL, command=choose(lambda: ws.panel("models")))
    elif now.state == engine_link.NOT_RUNNING:  # stopped, and Roodini does not start it by itself: a press does, or its settings
        if now.startable:
            menu.insert_command(0, label=canvas_start.START_ENGINE, command=choose(lambda: canvas_start.start_engine(ws)))
        menu.add_command(label=canvas_start.ENGINE_SETTINGS, command=choose(lambda: ws.panel("local_engine")))
    cw.menu_heading(menu, scope + cloud, bar.fonts.small)
    if routed:
        choices, current = _routes(data, mode), data["routes"][mode]
    else:
        choices, current = _computers(service, data), _shared(service, data)

    def check(source=None):
        def finish(found):
            # Keep server URLs and backend error details out of the floating notice.
            if found.ok:
                ws.notice(f"Connected to {names.inline(found.name)}.")
            elif found.answered and source is not None:
                ws.notice(f"Now set to {found.name}, but it is not answering.")
            else:
                ws.notice(found.text if found.remote or not found.answered
                          else "Could not connect. Check Computer settings.")

        _check_computer(bar, mode, source, finish)

    def switch(key, name):
        if key == current:
            return
        fresh = service.routes.describe()
        if fresh["enabled"] != routed:
            ws.notice("Computer assignments changed. Choose the computer again.")
            return
        if not routed:
            check(key)
            return
        try:
            service.configure_engines(True, {**fresh["routes"], mode: key})
        except Reading:
            ws.later.wait(lambda: switch(key, name))
            return
        except (RuntimeError, ValueError, OSError):
            ws.notice("Could not save the computer assignment. Check Computer settings.")
            return
        bar.refresher.wake.set()
        ws.notice(f"{scope} set to {name}.")

    if _own(service):  # the usual address of a ComfyUI, for whoever has one: beside Roodini's own engine it read as this computer again
        choices = [(name, key) for name, key in choices if key != ON_THIS_PORT or key == current or service.routes.was_used(key) is True]
    if choices:
        menu.engine_choice = tk.StringVar(menu, current)
        # Where each computer is (round 4 #29): this computer first, then the ones in your network, each with
        # whether it is on.
        placed = {}
        for name, key in choices:
            placed.setdefault(_place(service, key), []).append((name, key))
        for place in names.PLACES:
            if not placed.get(place):
                continue
            if len(placed) > 1:  # else it only says the computer's own name once more, or what goes without saying
                cw.menu_heading(menu, place, bar.fonts.small)
            for name, key in placed[place]:
                menu.add_radiobutton(label=_marked(service, bar.fonts.body, name, key, px(340)), value=key,
                                     variable=menu.engine_choice, command=choose(lambda k=key, n=name: switch(k, n)))
    else:
        cw.menu_heading(menu, data["shared"])
    if cloud:
        cw.menu_heading(menu, names.CLOUD, bar.fonts.small)
        cw.menu_heading(menu, f"{canvas_cloud.provider_name(model)} · runs this tool")
    menu.add_separator()
    menu.add_command(label="Check connection", command=choose(check))
    menu.add_command(label="Computer settings…", command=choose(lambda: ws.panel("engine")))


def _assign(card, status, enabled, mode=None, choice=None, then=None):
    """Which computer each tool uses. Whether it is saved; ``then`` is called where that had to wait for a moment."""
    service = card.bar.service
    if choice == "other":
        choice = simpledialog.askstring("Other computer", "ComfyUI address, without a user name or password",
                                        parent=card.body.winfo_toplevel())
        if not choice:
            return False
        try:
            choice = server_address(choice)  # as "Add a computer" takes it: studio:8188 will do
        except ValueError:
            status.configure(text=NO_ADDRESS, fg=WARNING)
            return False
    routes = dict(service.routes.describe()["routes"])
    if mode:
        routes[mode] = choice
    try:
        service.configure_engines(enabled, routes)
    except Reading:
        def again():
            if not card.closed and _assign(card, status, enabled, mode, choice, then) and then is not None:
                then()

        card.ws.later.wait(again)
        return False
    except (RuntimeError, ValueError, OSError) as exc:
        status.configure(text=str(exc), fg=WARNING)
        return False
    card.bar.refresher.wake.set()
    status.configure(text="Computer assignments saved.", fg=cw.MINT)
    return True


def _return_invokes(button):
    """Aqua's default button binding only guarantees Space. Handle Enter once."""
    def activate(_event):
        if ui.enter_counts(button):
            button.invoke()
        return "break"

    button.bind("<Return>", activate)
    button.bind("<KP_Enter>", activate)


def _focus_after_layout(target, panel):
    """Ask for focus on an explicit transition, never on a periodic card refresh."""
    previous = target.focus_get()
    target.update_idletasks()
    if not target.winfo_exists():
        return
    target.focus_set()

    def settle():
        if not target.winfo_exists() or not target.winfo_viewable() or str(target["state"]) == "disabled":
            return
        # On Aqua a redraw can put focus back on the card header. Respect a
        # subsequent Tab into the other field or a change to another window.
        current = target.focus_get()
        top = target.winfo_toplevel()
        if current is target:
            return
        if current is None or (current.winfo_toplevel() is top and (
            current is previous or not str(current).startswith(str(panel) + ".")
        )):
            target.focus_set()

    # Outlive controls that may be destroyed before the next geometry pass.
    target._root().after_idle(settle)


def _server_form(card, parent, done):
    """Save an offline server without changing the current shared or per-tool destination."""
    bar = card.bar
    service = bar.service
    form = cw.frame(parent)
    cw.label(cw.frame(form, pady=(0, 7)), ADD_COMPUTER, bold=True)
    _hint(form, "ComfyUI address")
    address = tk.StringVar(form)
    host = cw.entry(cw.frame(form, pady=4), address, expand=True, fill="x")
    ui.tip(host, hint("computer.address"))
    _hint(form, "Its name or number and the port, such as studio:8188.")
    _hint(cw.frame(form, pady=(12, 0)), "Name (optional)")
    name = tk.StringVar(form)
    label = cw.entry(cw.frame(form, pady=4), name, expand=True, fill="x")
    ui.tip(label, hint("computer.name"))
    status = _hint(form, "Save now, then choose the computer when you want to use it.")
    saving = False

    def cancel(_event=None):
        if not saving:
            form.destroy()
            done("")
        return "break"

    def finish(row, message):
        nonlocal saving
        if not form.winfo_exists():
            return
        saving = False
        if row:
            form.destroy()
            done(message)
            return
        for item in fields:
            cw.enable(item, True)
        status.configure(text=message, fg=WARNING)
        _focus_after_layout(label if message.startswith(ABOUT_NAME) else host, form)

    def submit(_event=None):
        nonlocal saving
        if saving:
            return "break"
        server, title = address.get().strip(), name.get().strip()
        if not server:
            status.configure(text="Enter a ComfyUI address.", fg=WARNING)
            _focus_after_layout(host, form)
            return "break"
        if service.busy():
            status.configure(text="Wait for the current operation to finish, then save.", fg=WARNING)
            return "break"
        existing = set(service.routes.sources)
        saving = True
        for item in fields:
            cw.enable(item, False, SAVING)
        status.configure(text=SAVING, fg=cw.DIM)

        def work():
            row = None
            try:
                row = service.add_server(title, server)
                prefix = "Already saved as" if row["id"] in existing else "Saved"
                message = f"{prefix} {row['name']}. Choose it from a computer menu to use it."
            except ValueError as exc:
                # Parser errors can echo pasted input. Only show the safe name guidance.
                message = str(exc) if str(exc).startswith(ABOUT_NAME) else NO_ADDRESS
            except RuntimeError:
                message = "Roodini is busy. Wait a moment and save again."
            except Exception:  # noqa: BLE001 - keep account details, paths and addresses out of the card
                message = "Could not save the computer. Check that Roodini can write its settings."
            bar.call_soon(finish, row, message)

        threading.Thread(target=work, name="Roodini save server", daemon=True).start()
        return "break"

    def remove(key):
        try:
            text, color = f"Removed {service.remove_server(key)}.", cw.MINT
        except Reading:
            card.ws.later.wait(lambda: None if card.closed else remove(key))
            return
        except (RuntimeError, ValueError) as exc:  # Roodini's own sentences
            text, color = str(exc), WARNING
        except OSError:
            text, color = "Could not remove the computer. Check that Roodini can write its settings.", WARNING
        status.configure(text=text, fg=color)
        added()

    def added():
        """The computers added before, each with Remove."""
        for child in before.winfo_children():
            child.destroy()
        rows = [(key, source.label) for key, source in service.routes.sources.items()
                if key.startswith("server-") and hasattr(source, "label")]
        if rows:
            cw.line(before)
            _hint(before, ADDED_BEFORE)
        for key, title in rows:
            row = cw.frame(before, pady=2)
            cw.label(row, _short_label(title, bar.fonts.body, px(240)))
            ui.tip(cw.button(row, "Remove", lambda k=key: remove(k), tone="flat", side="right"), hint("computer.remove"))

    actions = cw.frame(form, pady=(9, 0))
    before = cw.frame(form, pady=(6, 0))
    added()
    dismiss = cw.button(actions, "Cancel", cancel, tone="flat")
    save = cw.button(actions, SAVE_COMPUTER, submit, tone="go", expand=True, fill="x")
    ui.tip(save, hint("computer.save"))
    fields = host, label, dismiss, save
    for item in fields:
        item.bind("<Escape>", cancel)
    for item in (host, label):
        item.bind("<Return>", submit)
        item.bind("<KP_Enter>", submit)
    _return_invokes(dismiss)
    _return_invokes(save)
    _focus_after_layout(host, form)
    return cancel


def engine(card):
    body = _body(card, "Computer", "engine")
    service = card.bar.service
    selector = cw.frame(body)
    area = cw.frame(selector)

    cancel_form = pictures = None

    def escape(event):
        if cancel_form:
            return cancel_form(event)
        if pictures is not None and pictures.escape():  # in Delete them's question Esc means Keep them
            return "break"
        card.close()
        return "break"

    # Escape also works after focus moves to a tab or back to the window itself.
    if getattr(card, "window", None) is not None:
        card.window.bind("<Escape>", escape)
        card.own_escape = escape

    def add():
        nonlocal cancel_form
        if cancel_form:
            return

        def done(message):
            nonlocal last, cancel_form
            cancel_form = last = None
            selector.pack(fill="x")
            refresh()
            if message:
                status.configure(text=message, fg=cw.MINT)
            _focus_after_layout(add_button, selector)

        selector.pack_forget()
        cancel_form = _server_form(card, body, done)

    card.open_server_form = add
    add_button = cw.button(cw.frame(selector, pady=(0, 6)), ADD_COMPUTER, add, expand=True, fill="x")
    ui.tip(add_button, hint("computer.add"))
    # While the tool's computer is not ready, the card starts by saying so (its cause, or that it connects).
    now = computer_of(card.bar, mode_for(card.ws.mode))
    waiting = now.remote and now.state != engine_link.READY
    status = _hint(selector, now.sentence if waiting else "Changes to computer assignments save immediately.")
    if waiting:
        status.configure(fg=WARNING if now.state == engine_link.NOT_ANSWERING else cw.DIM)
    actions = cw.frame(selector, pady=(9, 0))
    ui.tip(cw.button(actions, "View logs", service.app.open_log_folder, tone="flat"), hint("computer.logs"))
    check = cw.button(actions, "Check", lambda: _connect(card, status), tone="go", side="right", fill="x", expand=True)
    ui.tip(check, lambda _event: _about_check(card))
    _return_invokes(add_button)
    _return_invokes(check)
    is_off = canvas_start.part_line(card, selector, wrap=lambda: px(352), find=canvas_start.engine_off, tone="go", pady=(0, 8), before=area)
    pictures = Pictures(card, selector)  # what Roodini keeps in ComfyUI's folders, and Delete them
    last = None

    def refresh():
        nonlocal last
        if not selector.winfo_manager():
            return
        is_off()
        data = service.routes.describe()
        pictures.refresh(data)
        target = mode_for(card.ws.mode).title() if data["enabled"] else ""
        key = data, _managed(card), target
        if last == key:
            return
        last = key
        check.configure(text=f"Check {target}" if target else "Check")
        for child in area.winfo_children():
            child.destroy()
        multi = tk.BooleanVar(area, value=data["enabled"])
        def switch_mode():
            if _assign(card, status, multi.get(), then=refresh):
                refresh()
            else:
                multi.set(data["enabled"])

        ui.tip(cw.check(cw.frame(area, pady=4), "Choose a computer for each tool", multi, switch_mode),
               hint("computer.each"))
        if data["enabled"]:
            for mode in MODES:
                row = cw.frame(area, pady=3)
                cw.label(row, mode.title()).configure(width=10, anchor="w")
                choices = _routes(data, mode)
                label = next((n for n, key in choices if key == data["routes"][mode]), "Choose")
                button = _pick(row, _short_label(label, card.bar.fonts.body, px(207)),
                               [*choices, ("Other ComfyUI URL…", "other")],
                               lambda k, m=mode: _assign(card, status, True, m, k, refresh) and refresh(),
                               lambda m=mode: data["routes"][m], expand=True, fill="x")
                ui.tip(button, hint("computer.tool").but(FOR_EDIT if mode == "edit" else None))
        else:
            choices = _computers(service, data)
            _hint(area, EVERY_TOOL)
            if choices:
                button = _pick(cw.frame(area, pady=5), _short_label(data["shared"], card.bar.fonts.body, px(280)),
                               choices, lambda key: _connect(card, status, source=key), lambda: _shared(service, data),
                               expand=True, fill="x")
                ui.tip(button, hint("computer.choose"))
            else:
                cw.label(cw.frame(area, pady=6), _short_label(data["shared"], card.bar.fonts.bold, px(320)), bold=True)
        if _managed(card):
            ui.tip(cw.button(cw.frame(area, pady=4), SETUP_HERE, lambda: card.ws.panel("local_engine"),
                             fill="x", expand=True), hint("computer.setup"))
        cw.line(area)

    refresh()
    return refresh


def _managed(card):
    service = card.bar.service
    return not service.app.settings.remote_fibo and service.app_for(card.ws.mode) is service.app


def _about_check(card):
    """What Check does: on this computer it also starts the AI engine, where Roodini may start it."""
    about = hint("computer.check")
    if not _managed(card):
        return about
    return about.but(CHECK_HERE + (STARTS_IT if card.bar.service.app.settings.autostart else ""))


def generation(card):
    """Edit a private draft. Closing the card leaves both the app and pending jobs alone."""
    body = _body(card, "Generation settings")
    bar = card.bar
    service = bar.service
    remote = service.app_for(card.ws.mode).settings.remote_fibo
    settings = service.app.settings
    fields = {}
    original = {}
    managed = ("steps", "cfg", "grow_percent", "feather_percent")
    controls = [(key, label, kind) for key, label, kind in SETTINGS if key in managed]

    def field(key, kind):
        value = getattr(settings, key)
        original[key] = value
        fields[key] = kind(body, value)
        return fields[key]

    def toggle(key, label):
        box = cw.check(cw.frame(body, pady=3), label, field(key, tk.BooleanVar))
        ui.tip(box, hint("gen." + key))
        return box

    def slider(key, label, low, high):
        row = cw.frame(body)
        cw.label(row, label, color=cw.DIM)
        control = tk.Scale(row, from_=low, to=high, resolution=1, orient="horizontal", variable=field(key, tk.DoubleVar),
                           length=px(164), **cw.slider(), highlightthickness=0, bd=0, bg=cw.BG, fg=cw.TEXT, activebackground=cw.MINT,
                           troughcolor=cw.FIELD)
        control.pack(side="right", padx=px(4))
        # A whole-percent scale can round an existing fractional value on creation.
        # Treat that initial display as unchanged until the user actually edits it.
        original[key] = fields[key].get()
        ui.tip(control, hint("gen." + key))
        return control

    def picker(key, label, options):
        row = cw.frame(body, pady=4)
        cw.label(row, label)
        selected = field(key, tk.StringVar)

        def choose(value):
            selected.set(value)
            button.configure(text=options[value] + "   ▾")
            refresh()

        button = _pick(row, options[selected.get()], [(name, k) for k, name in options.items()], choose, selected.get, side="right")
        ui.tip(button, hint("gen." + key))

    # Which jobs these settings reach, said once at the top (round 4 #30): on a shared computer only an Edit with a
    # model picked by hand (Automatic, Expand, Remove and Generate run with their own, edit_plan.SETTINGS,
    # outpaint.SETTINGS, removal_plan.SETTINGS, App.generative_fill's removal branch, App.text_to_image).
    if remote:
        _hint(body, GENERATION_SHARED)
    if not remote:
        for key, label, _ in controls:
            row = cw.frame(body, pady=3)
            cw.label(row, label)
            entry = cw.number(row, field(key, tk.StringVar), side="right", width=9)
            ui.tip(entry, hint("gen." + key))
        cw.line(body)

    feathering = toggle("auto_feather", "Auto-feather selection")
    feather = slider("auto_feather_percent", "Feather area (%)", 0, 100)
    if not remote:
        # Auto-feather works only in the selection edits of shared computers' models
        # (workflow.SELECTION_EDIT_TEMPLATES, App.generative_fill); Roodini installs none of them.
        _hint(body, FEATHER_UNUSED)
        _enable(card, feathering, False, FEATHER_UNUSED)
        _enable(card, feather, False, FEATHER_UNUSED)
    if remote:
        cw.line(body)
        _hint(body, FIBO_ONLY)
        picker("fibo_edit_mode", "FIBO edit", FIBO_EDIT_MODES)
        picker("fibo_context_mode", "Image context", FIBO_CONTEXT_MODES)
        context = slider("fibo_context_percent", "Context margin (%)", 25, 200)
        toggle("fibo_boundary_match", "Match boundary colors")
        strength = slider("fibo_boundary_strength", "Match strength (%)", 0, 100)
    cw.line(body)
    status = _hint(body, "Changes apply to future jobs when saved.")

    def refresh():
        if remote:
            _enable(card, feather, fields["auto_feather"].get(), FEATHER_FIRST)
            _enable(card, context, fields["fibo_context_mode"].get() != "full", CONTEXT_FIRST)
            _enable(card, strength, fields["fibo_boundary_match"].get(), MATCH_FIRST)
        for scale_bar in (feather, context, strength) if remote else (feather,):
            # A switched-off slider's value is greyed too: bright, it reads as if it still counted.
            scale_bar.configure(fg=cw.TEXT if str(scale_bar.cget("state")) == "normal" else cw.DISABLED)

    def save():
        if service.busy():
            status.configure(text="Wait for the current job to finish.", fg=WARNING)
            return
        if remote != service.app_for(card.ws.mode).settings.remote_fibo:
            status.configure(text="The computer changed. Reopen Generation settings.", fg=WARNING)
            return
        values = {k: v.get() for k, v in fields.items()}
        if not remote:
            for key, label, kind in controls:
                try:
                    values[key] = kind(values[key])
                except ValueError:
                    status.configure(text=f"Check the value for {label}.", fg=WARNING)
                    return
        try:
            changes = validate_generation_settings({k: v for k, v in values.items() if v != original[k]})
            if changes:
                bar.api.post("/api/settings", changes)
        except ValueError as exc:
            status.configure(text=str(exc), fg=WARNING)
            return
        except (OSError, RuntimeError):
            status.configure(text="Could not save generation settings.", fg=WARNING)
            return
        bar.settings_view.generation_submitted()
        card.close()

    actions = cw.frame(body, pady=(8, 0))
    cw.button(actions, "Cancel", card.close, tone="flat")
    ui.tip(cw.button(actions, "Save settings", save, tone="go", fill="x", expand=True), hint("gen.save"))
    refresh()
    return refresh


def local_engine(card):
    """The settings of the AI engine on this computer, for whoever has a ComfyUI of their own: its folder, when it starts and
    stops, its options. What puts one here is the setup's card, and while there is none this one leads to it. Other computers
    manage their own."""
    bar = card.bar
    body = _body(card, OWN_TITLE)
    service = bar.service
    if not _managed(card):
        _hint(body, "This tool runs on another computer. Set up its ComfyUI on that computer.")
        return
    app = service.app
    settings = app.settings
    folder = tk.StringVar(body, settings.comfy_dir or "")
    autostart = tk.BooleanVar(body, settings.autostart)
    idle = tk.StringVar(body, settings.idle_timeout_minutes)
    extra = tk.StringVar(body, settings.extra_server_args or "")
    def browse():
        chosen = filedialog.askdirectory(title="Choose your ComfyUI folder", mustexist=True,
                                         parent=body.winfo_toplevel())
        if chosen:
            folder.set(chosen)

    first = cw.frame(body)
    # That the engine is off says the line below, with Start in the place of Stop. A second Start above everything else came with the press
    # of Stop, and in a small window the card then moved away and lost its buttons under the edge.
    way_in = canvas_start.way_in(card, body, tone="go", off=False, pady=(0, 10), before=first)
    cw.label(first, "ComfyUI folder")
    row = cw.frame(body, pady=4)
    ui.tip(cw.button(row, "Browse", browse, side="right"), hint("engine.browse"))
    ui.tip(cw.entry(row, folder, expand=True, fill="x"), hint("engine.folder"))
    ui.tip(cw.check(cw.frame(body, pady=4), "Start the AI engine with PhotoCraft", autostart), hint("engine.autostart"))
    row = cw.frame(body, pady=4)
    cw.label(row, "Stop after idle (minutes, 0 keeps running)")
    ui.tip(cw.number(row, idle, width=5, side="right"), hint("engine.idle"))
    cw.label(cw.frame(body, pady=(6, 0)), "Extra ComfyUI options")
    ui.tip(cw.entry(cw.frame(body, pady=4), extra, fill="x", expand=True), hint("engine.extra"))
    cw.line(body)
    status = _hint(body, "These settings are for the AI engine on this computer.")
    current = settings.comfy_dir

    def ready():
        if not _managed(card) or service.busy():
            status.configure(text="Check the selected computer and wait for any running job.", fg=WARNING)
            return False
        return True

    def save():
        if not ready():
            return
        try:
            minutes = int(idle.get())
            if minutes < 0:
                raise ValueError
        except ValueError:
            status.configure(text="Enter a whole number of minutes, zero or more.", fg=WARNING)
            return
        values = {"autostart": autostart.get(), "idle_timeout_minutes": minutes, "extra_server_args": extra.get()}
        changes = {k: v for k, v in values.items() if v != getattr(settings, k)}
        path = folder.get().strip()
        try:
            if path != (settings.comfy_dir or ""):
                app.use_comfy_dir(path)
                service.rescan_models()
                service.warm_up()
            if changes:
                bar.api.post("/api/settings", changes)
                if changes.get("autostart"):
                    service.warm_up()  # now, and not with the next run: "ready" is said of an engine that is
        except Exception:  # noqa: BLE001 - server errors can include options or credentials
            status.configure(text="Could not save. Check the ComfyUI folder and options.", fg=WARNING)
            return
        bar.refresher.wake.set()
        card.close()

    def stop():
        if ready():
            try:
                status.configure(text=service.stop_engine(), fg=cw.DIM)
            except (OSError, RuntimeError):
                status.configure(text="Could not stop the AI engine. Check the logs.", fg=WARNING)

    def start():
        if ready():
            service.start_engine(asked=True)
            bar.refresher.wake.set()
            status.configure(text=canvas_start.IT_STARTS, fg=cw.DIM)

    actions = cw.frame(body, pady=(8, 0))
    shown = None

    def refresh():
        """Stop the AI engine only once there is one, and Start while it is off; one bright button: the way to the setup's card while something is missing,
        Start where nothing else starts it, else Save."""
        nonlocal shown, current
        way_in()
        if settings.comfy_dir != current:  # it was chosen elsewhere meanwhile
            if folder.get() == (current or ""):
                folder.set(settings.comfy_dir or "")
            current = settings.comfy_dir
        facts = bar.refresher.get()
        state = facts.get("comfy_ok") is False, bool(canvas_start.needs_setup(bar))
        waits = not any(state) and facts.get("running") is False and facts.get("startable") is True  # for a press: nothing starts it by itself
        off = waits or (not any(state) and facts.get("resting") is True)
        if (*state, off, waits) == shown:
            return
        if waits and shown is None:
            status.configure(text=engine_link.OWN_OFF, fg=WARNING)
        shown = *state, off, waits
        for child in actions.winfo_children():
            child.destroy()
        if off:
            ui.tip(cw.button(actions, canvas_start.START_ENGINE, start, tone="go" if waits else "flat"), hint("engine.start"))
        elif not state[0]:
            ui.tip(cw.button(actions, STOP_ENGINE, stop, tone="flat"),
                   lambda _event: hint("engine.stop").but(None if settings.autostart else STAYS_OFF))
        ui.tip(cw.button(actions, "Save settings", save, tone="" if any(state) or waits else "go", fill="x", expand=True),
               hint("engine.save"))

    refresh()
    return refresh


def _job_line(service, tool):
    """What the job that just ended left behind, when it stopped because of its computer or was stopped: "" otherwise,
    and "" once JOB_LINE_S have passed (a card opened later is about the computer alone)."""
    try:
        st = service.state.snapshot()
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(st, dict) or not (st.get("engineLost") or st.get("state") == "cancelled"):
        return ""
    finished = st.get("finished")
    if not isinstance(finished, (int, float)) or time.time() - finished > JOB_LINE_S:
        return ""
    return JOB_LINES.get(tool, "")


JOB_LINE_S = 15.0


def connect_again(ws):
    """Try again, on the line a job leaves whose computer stopped answering: the reconnect card, which asks at once."""
    ws.panel("reconnect")
    attempt = getattr(ws.side, "attempt", None) if ws.side_key == "reconnect" else None
    if callable(attempt):
        attempt()


def reconnect(card):
    """A computer that does not answer: why, what a job left behind, and the ways on. Kept up to date while open:
    it closes by itself once the computer answers (canvas_bar.Workspace._surfaces)."""
    bar, ws = card.bar, card.ws
    mode = mode_for(ws.mode)
    service = bar.service
    computer = computer_of(bar, mode)
    card.computer_key = computer.key
    body = _body(card, "Reconnect")
    font = bar.fonts.bold
    title = cw.label(cw.frame(body, pady=4), ui.ellipsize(computer.name, font, px(240)) + " is not answering",
                     bold=True)
    line = _job_line(service, ws.mode)
    if line:
        _hint(body, line)
    cause = _hint(body, computer.sentence)
    status = _hint(body, "")
    data = service.routes.describe()
    trying: dict = {}

    def attempt(source=None):
        """Try again, or another computer: one check at a time, never a job."""
        already = connecting(service)
        if already:
            status.configure(text=f"Already connecting to {already}…", fg=cw.DIM)
            return
        if service.busy():
            status.configure(text=cw.WAIT_JOB, fg=WARNING)
            return
        other = source is not None
        trying.update(at=time.monotonic())

        def finish(found):
            trying.clear()
            if not status.winfo_exists():
                return
            if found.ok:
                card.close()
                ws.notice(f"Connected to {found.name}.")
                return
            if found.answered:
                text = f"{found.name} is not answering either." if other else f"{found.name} is still not answering."
            else:
                text = found.text
            status.configure(text=ui.ellipsize(text, bar.fonts.small, px(352)), fg=WARNING)

        _check_computer(bar, mode, source, finish)
        refresh()

    card.attempt = attempt

    def switch(key):
        if data["enabled"]:
            if _assign(card, status, True, mode, key, attempt):
                attempt()
        else:
            attempt(key)

    computers = _routes(data, mode) if data["enabled"] else _computers(service, data)
    if computers:
        width = px(340)
        marked = [(_marked(service, bar.fonts.body, name, key, width), key) for name, key in computers]
        button = _pick(cw.frame(body, pady=(12, 0)), "Choose another computer", marked, switch,
                       lambda: data["routes"][mode] if data["enabled"] else _shared(service, data), fill="x", expand=True)
        ui.tip(button, hint("computer.other").but(ONLY_THIS_TOOL if data["enabled"] else None))
    previous = getattr(service, "previous_source", None)
    if (not data["enabled"] and isinstance(previous, tuple) and len(previous) == 2
            and previous[0] != getattr(service.app.settings, "fibo_source", None)):
        ui.tip(cw.button(cw.frame(body, pady=(6, 0)),
                         "Back to " + ui.ellipsize(str(previous[1]), bar.fonts.body, px(260)),
                         lambda: attempt(previous[0]), fill="x", expand=True), hint("computer.back"))
    ui.tip(cw.button(cw.frame(body, pady=(6, 12)), "Computer settings", lambda: ws.panel("engine"),
                     fill="x", expand=True), hint("computer.settings"))
    actions = cw.frame(body)
    ui.tip(cw.button(actions, "View logs", service.app.open_log_folder, tone="flat"), hint("computer.logs"))
    ui.tip(cw.button(actions, "Try again", lambda: attempt(), side="right", tone="go", expand=True, fill="x"),
           hint("computer.again"))
    shown = {}

    def refresh():
        now = computer_of(bar, mode)
        if now.key != computer.key:
            return  # another tool's computer: the Workspace drops this card
        words = (ui.ellipsize(now.name, font, px(240)) + " is not answering", now.sentence)
        if shown.get("words") != words:
            shown["words"] = words
            title.configure(text=words[0])
            cause.configure(text=now.sentence)
        if trying:
            seconds = int(time.monotonic() - trying["at"])
            name = connecting(service) or now.name
            status.configure(text=f"Connecting to {name}… {seconds} s", fg=cw.DIM)

    return refresh


def cloud(card):
    body = _body(card, "Cloud services", "cloud")
    service = card.bar.service
    try:
        data = service.cloud_status()
    except (AttributeError, RuntimeError, ValueError, OSError):
        data = None
    if not isinstance(data, dict):
        _hint(body, "Cloud settings are unavailable in this build. Your existing computers are still available.")
        ui.tip(cw.button(cw.frame(body, pady=(10, 0)), "Computer settings", lambda: card.ws.panel("engine"), tone="go"),
               hint("computer.settings"))
        return
    enabled = tk.BooleanVar(body, data["enabled"])
    uploads = tk.BooleanVar(body, data["allow_images"])
    # Off until the artist ticks it, including in settings saved before it existed.
    automatic = tk.BooleanVar(body, data.get("allow_automatic", False))
    row = cw.frame(body, pady=3)
    ui.tip(cw.check(row, "Use cloud services", enabled), hint("cloud.use"))
    cw.label(row, PRICES, small=True, color=WARNING, side="right")
    _hint(body, "Cloud models you add can send prompts to enabled providers.")
    # The three consent switches share one group, so the card keeps its height.
    switch = cw.check(cw.frame(body, pady=(0, 1)), AUTOMATIC, automatic)
    ui.tip(switch, hint("cloud.automatic"))
    _hint(body, "When off, Automatic stays on your computers.")
    ui.tip(cw.check(cw.frame(body, pady=(0, 1)), "Allow sending the image and mask", uploads), hint("cloud.pictures"))
    _hint(body, "Providers may receive the entire visible image.")
    section = cw.frame(body, pady=(9, 3))
    cw.label(section, "PROVIDERS", small=True, color=cw.DIM)
    count = sum(p["configured"] for p in data["providers"].values())
    summary = f"{count} key{'s' if count != 1 else ''} configured" if count else "No keys configured"
    cw.label(section, summary, small=True,
             color=cw.DIM, side="right")
    if data.get("notice"):  # the one-time import of the old variables, while it still matters
        _hint(body, data["notice"], color=cw.MINT)
    if not data.get("can_save", True):
        _hint(body, data.get("storage") or "Keys cannot be saved on this computer.", color=WARNING)
    states = {}
    card.cleanup = lambda: None
    status = None  # the footer line, made below the rows

    def say(text, color=cw.DIM):
        if status is not None and status.winfo_exists():
            status.configure(text=text, fg=color)

    def save_key(provider, name, value, field, forget):
        """Save at once, in the key store: the field is emptied before anything else happens."""
        key = value.get().strip()
        value.set("")
        if not key:
            say(f"Paste the {name} key first.", WARNING)
            return
        try:
            fresh = service.configure_cloud({"providers": {provider: {"key": key}}})["providers"][provider]
        except Exception:  # noqa: BLE001 - never include private key data or provider errors in the UI
            say("Could not save the key. Check it and wait for active jobs to finish.", WARNING)
            return
        data["providers"][provider].update(configured=fresh.get("configured", True), hint=fresh.get("hint", ""))
        _key_words(field, data["providers"][provider])
        _enable(card, forget, True)
        say(f"{name} key saved.")

    def forget_key(provider, name, field, forget):
        if not messagebox.askyesno("Cloud services", f"Forget the saved {name} key?",
                                   parent=body.winfo_toplevel(), default="no"):
            return
        try:
            service.configure_cloud({"providers": {provider: {"clear": True}}})
        except Exception:  # noqa: BLE001
            say("Could not forget the key. Wait for active jobs to finish.", WARNING)
            return
        data["providers"][provider].update(configured=False, hint="")
        _key_words(field, data["providers"][provider])
        _enable(card, forget, False, NO_KEY)
        say(f"{name} key forgotten.")

    def provider_row(provider, item):
        cw.line(body)
        row = cw.frame(body, pady=2)
        states[provider] = tk.BooleanVar(row, item["enabled"])
        name = item["name"]
        switch = cw.check(row, name, states[provider])
        ui.tip(switch, hint("cloud.provider", role=ROLES.get(provider, PAINTS)))
        value = tk.StringVar(row, "")
        # The lambdas run later, once field and forget exist.
        forget = cw.button(row, "Forget", lambda: forget_key(provider, name, field, forget), tone="flat", side="right")
        ui.tip(forget, hint("cloud.key.forget"))
        keep = cw.button(row, "Save", lambda: save_key(provider, name, value, field, forget), side="right")
        ui.tip(keep, hint("cloud.key.save"))
        field = cw.entry(row, value, width=11, placeholder="Paste key", side="right", padx=(6, 4))
        field.configure(show="\u2022")  # masked
        ui.tip(field, hint("cloud.key"))
        field.bind("<Return>", lambda _e: save_key(provider, name, value, field, forget))
        _key_words(field, item)
        _enable(card, forget, bool(item["configured"]), NO_KEY)
        if not data.get("can_save", True):
            for control in (field, keep):
                _enable(card, control, False, data.get("storage") or "Keys cannot be saved on this computer.")
        if item.get("sends"):  # what this provider is sent, where it differs from the others
            _hint(body, item["sends"])

    for provider, item in data["providers"].items():
        provider_row(provider, item)
    cw.line(body)
    status = _hint(body, "Keys save at once. Other changes apply when you save.")

    def save():
        changes = {}
        for key, var in states.items():
            change = {}
            if var.get() != data["providers"][key]["enabled"]:
                change["enabled"] = var.get()
            if change:
                changes[key] = change
        ticks = (("enabled", enabled.get()), ("allow_images", uploads.get()), ("allow_automatic", automatic.get()))
        patch = {k: v for k, v in ticks if data.get(k, False) != v}
        if changes:
            patch["providers"] = changes
        try:
            if patch:
                service.configure_cloud(patch)
        except Exception:  # noqa: BLE001 - never include private key data or provider errors in the UI
            status.configure(text="Could not save. Check the key and wait for active jobs to finish.", fg=WARNING)
            return
        card.bar._fill_models()
        card.close()
        card.ws.notice("Cloud settings saved.")

    def local_only():
        enabled.set(False)
        uploads.set(False)
        automatic.set(False)
        status.configure(text="Save to keep Automatic on your existing computers.")

    footer = cw.frame(body, pady=(7, 0))
    ui.tip(cw.button(footer, YOUR_COMPUTERS, local_only, tone="flat"), hint("cloud.local"))
    ui.tip(cw.button(footer, "Save settings", save, tone="go", icon="check", fill="x", expand=True, side="right"),
           hint("cloud.save"))


def _key_words(field, item):
    """The grey words in a provider's key box: whether a key is saved, and its last four characters at most."""
    words = ("Saved · ends " + item["hint"]) if item.get("configured") and item.get("hint") else (
        "Saved" if item.get("configured") else "Paste key")
    hint = getattr(field, "placeholder", None)
    if hint is not None:
        hint.examples = (words,)
        hint.configure(text=words)


def _selects(row):
    """A model the Select tool uses (catalog capability "select"): not runnable, as it never generates, but a model
    of its own that Manage models offers, downloads and removes like the others."""
    return "select" in (row.get("capabilities") or ())


def _visible_rows(rows, installed, tool, query):
    wanted = FILTERS[tool]
    query = query.strip().casefold()
    result = []
    for row in rows:
        there = installed or row.get("runnable") or _selects(row) or row.get("partial") or row.get("removable")
        if bool(row.get("installed")) != installed or not there:
            continue
        caps = row.get("capabilities") or ()
        if wanted:
            if tool != "Expand" and "supportedModes" in row:
                if tool.lower() not in row["supportedModes"]:
                    continue
            elif wanted not in caps and not (wanted == "remove" and "fill" in caps):
                continue
        if query and query not in f"{row['name']} {row['id']}".casefold():
            continue
        result.append(row)
    return sorted(result, key=lambda r: (not r.get("active"), r["name"].casefold()))


def models(card):
    body = _body(card, "Manage models")
    body.pack_configure(fill="both", expand=True)
    return canvas_cloud.manage(card, body, _local_models, _pick, _hint)


def _local_models(card, body):
    bar = card.bar
    query = tk.StringVar(body)
    installed, tool = True, "All tools"
    scope_state = tk.StringVar(body, "none")
    targets = {}
    last = None

    def change(view, filter_label):
        nonlocal installed, tool
        installed, tool = view, filter_label
        for flag, tab in tabs.items():
            tab.configure(bg=cw.ACTIVE if flag == installed else cw.BG, fg=cw.MINT if flag == installed else cw.DIM)
        picker.configure(text=tool + "   ▾")
        refresh()

    def again():
        """Nothing in the list has changed, but what a press has shown was not done. It stays where it was scrolled to."""
        nonlocal last
        last = last and (None, *last[1:])
        refresh()

    def toggle_all():
        try:
            bar.api.post("/api/models/visibility-all", {"perMode": scope_state.get() == "all", "models": targets})
        except (OSError, ValueError, RuntimeError):
            again()
            status.configure(text="Could not save model visibility.", fg=WARNING)
            return
        bar.refresh_model_visibility()
        refresh()

    def toggle(row, update):
        try:
            bar.api.post("/api/models/visibility", {"id": row["id"], **update})
        except (OSError, ValueError, RuntimeError):
            inventory.invalidate(row["id"])
            again()
            status.configure(text="Could not save the model preference.", fg=WARNING)
            return
        bar.refresh_model_visibility()
        refresh()

    def token_state():
        """Saved or not and the last four characters at most (App.hf_key_status); never the key."""
        try:
            info = bar.service.app.hf_key_status()
        except Exception:  # noqa: BLE001 - an older core: say nothing about the key
            info = None
        return info if isinstance(info, dict) else {}

    def show_token_state():
        info = token_state()
        _key_words(token_field, {"configured": info.get("saved", False), "hint": info.get("hint", "")})
        _enable(card, token_forget, bool(info.get("saved")), NO_KEY)
        if info.get("can_save") is False:
            for control in (token_field, token_save):
                _enable(card, control, False, info.get("problem") or "Keys cannot be saved on this computer.")

    def token():
        value = token_value.get().strip()
        token_value.set("")  # the box never keeps the key
        if not _managed(card) or bar.service.busy():
            status.configure(text="Choose this computer for the tool and wait for any running job.", fg=WARNING)
            return
        if not value:
            status.configure(text="Paste your Hugging Face key first.", fg=WARNING)
            return
        try:
            bar.api.post("/api/models/token", {"token": value})
        except Exception:  # noqa: BLE001 - never display credential or storage errors
            status.configure(text="Could not save the Hugging Face key.", fg=WARNING)
            return
        status.configure(text="Hugging Face key saved.", fg=cw.MINT)
        show_token_state()
        bar.refresher.wake.set()

    def forget_token():
        if not _managed(card) or bar.service.busy():
            status.configure(text="Choose this computer for the tool and wait for any running job.", fg=WARNING)
            return
        if not messagebox.askyesno("Hugging Face", "Forget the saved Hugging Face key?",
                                   parent=body.winfo_toplevel(), default="no"):
            return
        try:
            bar.api.post("/api/models/token", {"forget": True})
        except Exception:  # noqa: BLE001
            status.configure(text="Could not forget the Hugging Face key.", fg=WARNING)
            return
        status.configure(text="Hugging Face key forgotten.", fg=cw.MINT)
        show_token_state()
        bar.refresher.wake.set()

    def remove(row):
        if not _managed(card) or bar.service.busy():
            status.configure(text="Choose this computer for the tool and wait for any running job.", fg=WARNING)
            return
        try:
            plan = bar.service.app.uninstall_plan(row["id"])
        except (BackendError, OSError, ValueError) as err:
            status.configure(text=str(err), fg=WARNING)
            return
        if not plan.goes:
            card.ws.notice(plan.says)
        elif messagebox.askyesno("Uninstall model", plan.ask, detail=plan.says, default="no", parent=body.winfo_toplevel()):
            request(row["id"], "Uninstall", plan.goes)

    def look_again():
        """Refresh. The artist may have put model files into the folders of the ComfyUI here since. That reads something of each, so the
        toolbars do not wait for it."""
        here = _managed(card)

        def work():
            if here:
                bar.service.rescan_models()
            bar.refresher.wake.set()

        threading.Thread(target=work, name="Roodini looks for models", daemon=True).start()

    def told(words):
        card.ws.notice(words)
        if body.winfo_exists():
            again()  # nothing was sent: "Request sent" goes

    def request(model_id, action, named=None):
        service = bar.service
        target = service.app_for(card.ws.mode)
        if target is not service.app or target.settings.remote_fibo:
            status.configure(text="Manage another computer's models on that computer.", fg=WARNING)
            return

        def work():
            try:
                if action == "Stop":
                    service.stop_download(model_id)
                elif action == "Install":
                    target.queue_node_install(model_id)
                elif action == "Uninstall":
                    service.uninstall(model_id, named)
                else:
                    service.download(model_id)
            except BackendError as err:  # too little room, a login that is missing: the program's own words
                bar.call_soon(told, str(err))
            except Exception:  # noqa: BLE001 - present a brief local message on the UI thread
                bar.call_soon(told, "Could not update the model. Check the model settings.")
            bar.refresher.wake.set()

        threading.Thread(target=work, name="Roodini model request", daemon=True).start()
        status.configure(text="Request sent. Check model progress below.", fg=cw.MINT)

    def controls(listing, row):
        modes = row["visibleModes"]
        supported = row.get("supportedModes", ())
        scope = "Global" if modes is None else "Per mode"
        line = cw.frame(listing)
        if supported or modes is not None:
            def change_scope(value):
                if value != scope:
                    toggle(row, visibility_scope(row, value))

            picker = _pick(line, scope, [("Global", "Global"), ("Per mode", "Per mode")], change_scope, lambda: scope)
            picker.configure(padx=px(7), pady=px(3))
            ui.tip(picker, hint("models.scope"))
        if modes is None:
            var = tk.BooleanVar(line, row["visible"])
            box = cw.check(line, "Show in dropdown", var, lambda: toggle(row, {"visible": var.get()}))
            ui.tip(box, hint("models.show"))
        else:
            boxes = {mode: tk.BooleanVar(line, mode in modes) for mode in supported}

            def changed():
                toggle(row, {"modes": [mode for mode, var in boxes.items() if var.get()]})

            for mode, var in boxes.items():
                box = cw.check(line, mode.title(), var, changed, padx=1)
                ui.tip(box, hint("models.mode"))

    def model_row(listing, row):
        line = cw.frame(listing, pady=3)
        name = row["name"]
        progress = row.get("statusText") or ""
        detail = model_detail(row, row.get("neededBy", ""))
        visible = row["visible"] if row["visibleModes"] is None else bool(row["visibleModes"])
        action = ""
        if progress.startswith(("Downloading", "Waiting", LEAVES)):
            action, detail = "Stop", progress
        elif progress.startswith(("Installing", "Working", "Removing")):
            detail = progress
        elif not installed or row.get("missing_models"):  # its add-ons come with it (Service.download)
            action = "Resume" if row.get("partial") else "Download"
        elif row.get("missing_nodes"):
            action = "Install"
        removable = (_managed(card) and row.get("removable") and action != "Stop"
                     and not progress.startswith(("Installing", "Working", "Removing")))
        if removable:
            button = cw.button(line, "", lambda: remove(row), icon="trash", tone="flat", side="right")
            ui.tip(button, hint("models.delete"))
        about = hint("models.details", detail=name + "\n" + detail)
        if action and not row.get("remote"):
            button = cw.button(line, action, lambda: request(row["id"], action), side="right")
            ui.tip(button, hint({"Stop": "models.stop", "Install": "models.parts"}.get(action, "models.get")))
        else:
            button = cw.button(line, "ⓘ", lambda: messagebox.showinfo(
                name, detail, parent=body.winfo_toplevel()), tone="flat", side="right")
            ui.tip(button, about)
        column = cw.frame(line, side="left", expand=True)
        # A few plain words (round 4 #29); the full name with its codes is the tooltip and the ⓘ.
        plain_name = names.model(name, row.get("id", ""), "", names.computers(bar))
        title = model_label(column, plain_name, bar.fonts.bold, bold=True, color=cw.TEXT if visible else cw.DIM)
        ui.tip(title, about)
        model_label(column, detail, bar.fonts.small, small=True, color=cw.DIM)
        if row.get("problem"):  # the whole of it, on as many lines as it needs: it says what to do
            why = cw.label(column, row["problem"], small=True, color=WARNING, side="top", anchor="w", fill="x")
            why.configure(justify="left", wraplength=px(200))
            why.bind("<Configure>", lambda event: why.configure(wraplength=max(px(100), event.width)))
        if installed and row.get("runnable"):
            controls(listing, row)
        cw.line(listing)

    def refresh():
        nonlocal last, targets
        missing = way_in()
        facts = bar.refresher.get()
        rows = facts.get("rows") or []
        hidden = visibility_key(bar.service.app.settings)
        key = rows, hidden, query.get(), installed, tool, facts.get("error"), _managed(card), facts.get("comfy_ok"), missing
        if last == key:
            return
        reset = last is None or last[2:5] != key[2:5]
        last = key
        # Apply the switch to the whole installed inventory before search and tool filters.
        targets = {r["id"]: r["supportedModes"] for r in rows
                   if installed and r.get("installed") and r.get("runnable") and r.get("supportedModes")
                   and not r["id"].startswith("cloud:")}
        custom = sum(model_id in bar.service.app.settings.model_modes for model_id in targets)
        scope_state.set("none" if not custom else "all" if custom == len(targets) else "mixed")
        if targets:
            scope_button.pack(side="left", padx=px((0, 10)), before=status)
            status.configure(wraplength=px(211))
        else:
            scope_button.pack_forget()
            status.configure(wraplength=px(352))
        matches = [visibility_row(bar.service.app.settings, row)
                   for row in _visible_rows(rows, installed, tool, query.get())]
        if _managed(card) and not installed:
            token_row.pack(after=summary, fill="x")
        else:
            token_row.pack_forget()
        inventory.populate(matches, model_row, reset=reset, scope=_managed(card))
        words = "Global applies to every supported tool." if installed else "Choose a model to download."
        if targets:
            words = f"{custom} of {len(targets)} use Per mode."
        if not matches:
            words = "No matching models." if query.get() else "No models available for this filter."
            if installed and not query.get():
                # The Installed tab says what is installed; "available" is the other tab's word (live, round 4).
                some = bool(_visible_rows(rows, True, "All tools", ""))
                words = NONE_FOR_TOOL.format(tool=tool) if some and tool != "All tools" else NONE_INSTALLED
            if not rows:
                if card.ws.mode == "select":
                    words = (SELECT_ELSEWHERE if not _managed(card)
                             else engine_link.OWN_SENTENCES[engine_link.NOT_INSTALLED] if facts.get("comfy_ok") is False
                             else "Looking for Select's model…")
                else:
                    words = "The computer is not available." if facts.get("error") else "No inventory for this tool."
            elif not installed and tool == "All tools":
                words = "No additional models available on this computer."
        said = missing and not matches and not query.get() and (installed or not rows)  # by the line with the way to the setup
        status.configure(text="" if said else words, fg=cw.DIM)

    def about_tab(which):
        """The list is that of the computer the tool works on."""
        there = "" if _managed(card) else bar.service.app_for(card.ws.mode).source_label()
        words = (INSTALLED_THERE if which else AVAILABLE_THERE).format(name=there) if there else None
        return hint("models.installed" if which else "models.available").but(words)

    strip = cw.frame(body, pady=(0, 9))
    tabs = {True: cw.button(strip, "Installed", lambda: change(True, tool), fill="x", expand=True),
            False: cw.button(strip, "Available", lambda: change(False, tool), fill="x", expand=True)}
    for flag, tab in tabs.items():
        ui.tip(tab, lambda _event, which=flag: about_tab(which))
    search = cw.frame(body, pady=(0, 8))
    cw.label(search, "Find", color=cw.DIM)
    ui.tip(cw.entry(search, query, placeholder="Model name", expand=True, fill="x"), hint("models.find"))
    picker = _pick(search, tool, [(k, k) for k in FILTERS], lambda key: change(installed, key), lambda: tool, side="right")
    ui.tip(picker, hint("models.tool"))
    summary = cw.frame(body)
    scope_button = cw.check(summary, "Per mode for all", scope_state, toggle_all)
    scope_button.configure(onvalue="all", offvalue="none", tristatevalue="mixed")
    ui.tip(scope_button, hint("models.all"))
    status = _hint(summary, "")
    token_row = cw.frame(body, pady=(0, 6))
    token_value = tk.StringVar(token_row, "")
    cw.label(token_row, "Hugging Face key", small=True, color=cw.DIM)
    token_forget = cw.button(token_row, "Forget", forget_token, tone="flat", side="right")
    ui.tip(token_forget, hint("models.key.forget"))
    token_save = cw.button(token_row, "Save", token, side="right")
    ui.tip(token_save, hint("models.key.save"))
    token_field = cw.entry(token_row, token_value, width=12, placeholder="Paste key", side="right", padx=(6, 4))
    token_field.configure(show="\u2022")  # masked
    token_field.bind("<Return>", lambda _e: token())
    ui.tip(token_field, hint("models.key"))
    show_token_state()
    rule = cw.line(body)
    way_in = canvas_start.way_in(card, body, pady=(4, 6), before=rule)  # while there is no engine here, or not one model
    inventory = ModelList(card, body)
    nav = cw.frame(body, pady=(8, 0))
    ui.tip(cw.button(nav, "Refresh", look_again, tone="flat"), hint("models.refresh"))
    inventory.navigation(nav)
    cw.button(nav, "Done", card.close, tone="go", icon="check", side="right", fill="x", expand=True)
    if card.ws.mode == "select":
        # Select's model: shown by itself, and where it can be got while none is installed.
        have = any(r.get("installed") and _selects(r) for r in bar.refresher.get().get("rows") or [])
        change(have, "Select")
    else:
        change(True, tool)
    return refresh
