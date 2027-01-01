# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The size of Roodini's interface: one factor for every measure, and sharp text on a scaled screen.

Every size in the Canvas toolbars and cards is written in the design's pixels, as on a screen at 100%. ``px`` turns it
into screen pixels: it is the one place the interface's size enters. The factor, ``SCALE``, is the screen's scale on
Windows, where Roodini asks to see the screen's real pixels (``screen_aware``) so that Windows no longer enlarges its
windows as pictures and its letters stay as sharp as PhotoCraft's; or the artist's Interface size setting. macOS and
Linux keep 1.0, as before, unless the setting says otherwise.

Positions on screen (PhotoCraft's window, the pointer, Tk's geometry) are all in the same pixels once the process is
aware, so they need no factor: only Roodini's own measures do.
"""

from __future__ import annotations

import sys
import weakref
from collections.abc import Callable

SCALE = 1.0
# bar.json: the artist's Interface size, "auto" (the default) or a percentage. Used at once (canvas_bar.Workspace.resized).
INTERFACE_SIZE = "canvasInterfaceSize"
SIZES = (100, 125, 150, 175)
# Only on a screen that still has this much room (design pixels) with them. On one of 4K that Windows shows at 200% every one of the
# others is smaller than what Automatic gives.
LARGER, ROOM = (200, 250, 300), (1200, 640)
_listeners: list = []  # weak references to callables (on_change)
_aware: bool | None = None


def px(value):
    """``value`` (a number of design pixels, or a tuple or list of them) in screen pixels, rounded to whole pixels.
    At 100% it is returned unchanged."""
    if isinstance(value, (tuple, list)):
        return type(value)(px(v) for v in value)
    if SCALE == 1.0:
        return value
    scaled = round(abs(value) * SCALE)
    return int(scaled if value >= 0 else -scaled)


def unpx(value):
    """Screen pixels back in design pixels (a pointer position on a drawn toolbar, a measured text). Not rounded."""
    if isinstance(value, (tuple, list)):
        return type(value)(unpx(v) for v in value)
    return value if SCALE == 1.0 else value / SCALE


def set_scale(value: float) -> float:
    """Use ``value`` as the interface's size from now on (fonts follow at once; toolbars and cards built afterwards
    take it). Returns the one it replaced."""
    global SCALE
    old = SCALE
    value = float(value)
    SCALE = 1.0 if not 0.5 <= value <= 4.0 else value
    if old != SCALE:
        for ref in list(_listeners):
            listener = ref()
            if listener is None:
                _listeners.remove(ref)
            else:
                listener()
    return old


def on_change(listener: Callable[[], None]) -> None:
    """Call ``listener`` whenever the factor changes (ui.Fonts resizes its fonts). Held weakly: a listener that goes
    away (fonts of a closed Tk) is dropped."""
    ref = weakref.WeakMethod(listener) if hasattr(listener, "__self__") else weakref.ref(listener)
    if ref not in _listeners:
        _listeners.append(ref)


def screen_aware() -> bool:
    """Ask Windows for the screen's real pixels, before the first Tk window. True when Roodini sees them (also when
    the process already did). System-aware rather than per monitor: Tk 8.6 does not redraw a window that moves to a
    screen of another scale, so Windows enlarges it there as before, and on the main screen the letters are sharp."""
    global _aware
    if _aware is not None:
        return _aware
    _aware = False
    if sys.platform != "win32":
        return False
    import ctypes

    user = ctypes.windll.user32
    try:
        user.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-2))  # DPI_AWARENESS_CONTEXT_SYSTEM_AWARE
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # PROCESS_SYSTEM_DPI_AWARE (Windows 8.1)
        except (AttributeError, OSError):
            try:
                user.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass
    _aware = _process_aware()
    return _aware


def _process_aware() -> bool:
    import ctypes

    user = ctypes.windll.user32
    try:
        user.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        return user.GetAwarenessFromDpiAwarenessContext(user.GetThreadDpiAwarenessContext()) > 0
    except (AttributeError, OSError):
        pass
    try:
        value = ctypes.c_int()
        if ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(value)) == 0:
            return value.value > 0
    except (AttributeError, OSError):
        pass
    try:
        return bool(user.IsProcessDPIAware())
    except (AttributeError, OSError):
        return False


def aware() -> bool:
    """Whether Roodini sees the screen's real pixels (``screen_aware`` was called and Windows agreed)."""
    return bool(_aware)


def screen_scale() -> float:
    """The screen's scale as Windows reports it to an aware process (1.25 at 125%), else 1.0."""
    if sys.platform != "win32" or not aware():
        return 1.0
    import ctypes

    user = ctypes.windll.user32
    try:
        dpi = user.GetDpiForSystem()
    except (AttributeError, OSError):
        try:
            user.GetDC.restype = ctypes.c_void_p
            dc = user.GetDC(None)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(ctypes.c_void_p(dc), 88)  # LOGPIXELSX
            user.ReleaseDC(None, ctypes.c_void_p(dc))
        except (AttributeError, OSError):
            return 1.0
    return dpi / 96 if dpi and 48 <= dpi <= 480 else 1.0


def chosen(prefs) -> str | int:
    """The Interface size the artist chose in bar.json: "auto", or one of SIZES."""
    value = prefs.get(INTERFACE_SIZE, "auto") if hasattr(prefs, "get") else "auto"
    return value if type(value) is int and value in SIZES + LARGER else "auto"


def offered(root) -> tuple[int, ...]:
    """The sizes one can choose on this screen, in percent."""
    try:
        wide, high = int(root.winfo_screenwidth()), int(root.winfo_screenheight())
    except Exception:  # noqa: BLE001 - without a screen: those that fit every one
        return SIZES
    return SIZES + tuple(size for size in LARGER if wide * 100 >= ROOM[0] * size and high * 100 >= ROOM[1] * size)


def next_size(root, step: int):
    """The next size larger (``step`` 1) or smaller (-1) than the one in use, as ``chosen`` writes it; None: there is none. The
    screen's own size is "auto", so that Smaller after Larger leaves everything as it was."""
    now, own = round(SCALE * 100), round(screen_scale() * 100)
    sizes = sorted({own, *offered(root)})
    found = [size for size in sizes if (size > now + 1 if step > 0 else size < now - 1)]
    if not found:
        return None
    size = found[0] if step > 0 else found[-1]
    return "auto" if size == own else size


def letters() -> int:
    """How large Roodini's letters are beside those of other programs on this screen, in percent: the browser follows the screen by itself."""
    return round(100 * SCALE / screen_scale())


def factor(choice, screen: float) -> float:
    """The factor for a ``choice`` (``chosen``) on a screen of scale ``screen``: Automatic follows the screen."""
    return screen if choice == "auto" else choice / 100


def label(choice) -> str:
    return "Automatic" if choice == "auto" else f"{choice}%"


def setup(root, prefs) -> float:
    """At start, before the first font or toolbar, and again when another size is chosen: the factor from the setting and
    the screen, and Tk's own scaling to match it, so that sizes Tk gives in points (its menus) follow too. Returns the
    factor.

    Not on a Mac: Tk reckons the sizes given in pixels through that number there as well, so that larger letters came out as
    small as before, in boxes that had grown. Its menus are the system's own."""
    screen, choice = screen_scale(), chosen(prefs)
    if choice in LARGER and choice not in (there := offered(root)):
        choice = max(there)  # it was chosen on a larger screen: the toolbar would have no room here
    value = factor(choice, screen)
    own = getattr(root, "_roodini_scaling", None)  # Tk's scaling as it was at first
    if (value != screen or own is not None) and root.tk.call("tk", "windowingsystem") != "aqua":
        try:
            base = root._roodini_scaling = float(root.tk.call("tk", "scaling")) if own is None else own
            root.tk.call("tk", "scaling", base * value / screen)
        except Exception:  # noqa: BLE001 - Tk keeps its own scaling
            pass
    set_scale(value)
    return value
