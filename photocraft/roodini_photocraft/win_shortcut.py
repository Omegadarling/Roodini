# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Queue Ctrl+Alt+O and Ctrl+Alt+K only while our editor or its floating controls are active, and single keys such as F1
and Esc for the moments in which Roodini has a use for them (``KEYS``). The worker that reads them also notes what the
artist's hand did last in PhotoCraft (``Hand``): that tells whose the next Enter or Esc is (canvas_keys), and whose the
arrow keys are (result_keys)."""

from __future__ import annotations

import ctypes as c
import queue
import sys
import threading
import time
from ctypes import wintypes as w
from typing import NamedTuple

from . import hands
from .pen import SUPPRESSED

_HOTKEY = 0x0312  # WM_HOTKEY
_ID = 0x524F  # "RO": this program's own hotkey id (OpenFill's was 0x4F46); the keys stay Ctrl+Alt+O
_O = 0x4F
# Ctrl+Alt+K, the way onto the toolbar for people who work without a mouse (canvas_keys). Neither PhotoCraft 0.25 nor
# Windows uses it; Ctrl+Alt+R would open PhotoCraft's Select and Mask.
_TOOLS_ID, _K = 0x524B, 0x4B  # "RK"
TOOLS = "tools"  # its name among the keys that were pressed
_NOREPEAT = 0x4000
_MODIFIERS = _NOREPEAT | 0x0002 | 0x0001  # MOD_NOREPEAT | CONTROL | ALT
# The keys Roodini borrows (Tether.want): (the hotkey's id, the virtual key). Without modifiers, so Shift+F1 and the
# like stay with the window in front. No keyboard layout writes anything with them.
KEYS = {
    "help": (0x5248, 0x70),  # "RH", F1: while a hint shows that has a section in the guide
    "escape": (0x5245, 0x1B),  # "RE", Esc: while Pick takes the clicks on the picture, or a card is open that it closes
    "enter": (0x524E, 0x0D),  # "RN", Enter: runs Remove while its brush is in the hand and something is painted
    "page_up": (0x5255, 0x21),  # "RU" and "RD": while the pointer is over a card that has more than it shows
    "page_down": (0x5244, 0x22),
    "previous": (0x524C, 0x25),  # "RL", Left, and "RR", Right: while results wait (result_keys)
    "next": (0x5252, 0x27),
    "up": (0x5250, 0x26),  # "RP", Up, and "RQ", Down: with them, so that PhotoCraft does not push the photo
    "down": (0x5251, 0x28),
}
RETRY_S = 2.0  # a key Windows refused (another program has it) is asked for again after this while it is wanted
LETTERS = range(ord("A"), ord("Z") + 1)  # Windows' codes of these keys
CTRL, ALT, F10, ESC, ENTER = 0x11, 0x12, 0x79, 0x1B, 0x0D
LASSO, SHIFT, WITH = ord("L"), 0x10, (CTRL, ALT, 0x5B, 0x5C)  # PhotoCraft's letter for its lassos; with one of the last it is none
TAP_S = 0.5  # Alt held for longer is meant for the wheel or a click, not for the menu bar
NEVER = float("-inf")
WAYS, POINTS, STEP = 12, 6000, 2  # presses whose way is kept; places on each; screen pixels from one to the next


class Way(NamedTuple):
    """A press of the main button that began on PhotoCraft's window, and where the pointer went until it was let go."""

    began: float
    ended: float
    points: tuple[tuple[int, int], ...]  # on the screen


class _Windows:
    def __init__(self):
        u = self.user = c.WinDLL("user32", use_last_error=True)
        u.GetKeyboardLayout.argtypes = [w.DWORD]
        u.GetKeyboardLayout.restype = w.HANDLE
        u.ToUnicodeEx.argtypes = [w.UINT, w.UINT, c.POINTER(c.c_ubyte), w.LPWSTR, c.c_int, w.UINT, w.HANDLE]
        u.PeekMessageW.argtypes = [c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
        u.GetAsyncKeyState.argtypes, u.GetAsyncKeyState.restype = [c.c_int], c.c_short

    def layout(self, thread):
        return self.user.GetKeyboardLayout(thread)

    def safe(self, layout, key=_O):
        # Never reserve AltGr+O (or K) on a layout which uses it for text or dead keys.
        # Bit 2 prevents ToUnicodeEx from changing the user's keyboard state.
        if not layout or sys.getwindowsversion().build < 14393:
            return False
        keys = (c.c_ubyte * 256)()
        for k in (0x11, 0xA2, 0x12, 0xA5):
            keys[k] = 0x80
        out = c.create_unicode_buffer(8)
        for caps in (0, 1):
            keys[0x14] = caps
            n = self.user.ToUnicodeEx(key, 0, keys, out, len(out), 4, layout)
            if n < 0 or (n > 0 and any(ord(ch) >= 32 for ch in out[:n])):
                return False
        return True

    def register(self):
        return bool(self.user.RegisterHotKey(None, _ID, _MODIFIERS, _O))

    def release(self):
        self.user.UnregisterHotKey(None, _ID)

    def register_tools(self):
        return bool(self.user.RegisterHotKey(None, _TOOLS_ID, _MODIFIERS, _K))

    def release_tools(self):
        self.user.UnregisterHotKey(None, _TOOLS_ID)

    def take(self, name):
        """Have one of KEYS sent here instead of to the window in front. False when Windows refuses."""
        code, key = KEYS[name]
        return bool(self.user.RegisterHotKey(None, code, _NOREPEAT, key))

    def give(self, name):
        self.user.UnregisterHotKey(None, KEYS[name][0])

    def held(self, name):
        return bool(self.user.GetAsyncKeyState(KEYS[name][1]) & 0x8000)

    def messages(self):
        """What was pressed: True for Ctrl+Alt+O, TOOLS for Ctrl+Alt+K, else the name of the borrowed key."""
        message = w.MSG()
        while self.user.PeekMessageW(c.byref(message), None, _HOTKEY, _HOTKEY, 1):
            pressed = message.wParam, (message.lParam >> 16) & 0xFFFF
            if pressed == (_ID, _O):
                yield True
            elif pressed == (_TOOLS_ID, _K):
                yield TOOLS
            else:
                yield from (name for name, key in KEYS.items() if key == pressed)


class Hand:
    """What the artist's hand did last in PhotoCraft, as far as it tells whose the next Enter or Esc is (canvas_keys), and
    whose the arrow keys are (result_keys). Asked on the worker's thread, never hooked. PhotoCraft tells neither whether one of its fields has the cursor nor whether a
    menu of its menu bar is open. A press on its panels says that the one may be, Alt or F10 the other."""

    def __init__(self, windows):
        self.windows = windows  # hands._Windows
        self.press = None  # (when, "photocraft" or "roodini", (x, y) on the screen) of the last press of a mouse button
        self.released = NEVER  # when the last of them was let go
        self.menus = NEVER  # when a key last put the keyboard on PhotoCraft's menu bar, or opened a menu there
        # The same as long as it is still there: the key again, Esc or Enter leads back, and so does a press of the mouse.
        self.on_bar = NEVER
        self.escaped = NEVER  # when Esc was pressed last while PhotoCraft had the keyboard
        # When L, and nothing with it, was let go last there. Not when it was pressed: PhotoCraft gives back the tool from before a
        # letter that was held as long as somebody needed another one. And when another letter was pressed: the name of a layer, say.
        self.lasso, self._lasso_down, self.wrote = NEVER, False, NEVER
        # When a pen or a finger was used last instead of the mouse. Over PhotoCraft Windows tells nobody where it is and
        # that it presses (pen.py), and says only that it shows no pointer for it.
        self.pen = NEVER
        self.ways = ()  # the last WAYS presses over PhotoCraft, oldest first (strokes); a new tuple with each
        self._way = None  # [when, places, which button] of the one that goes on
        self._down = True  # a button that is down at first was pressed before anybody looked
        self._was = {}  # which keys were down at the last look
        self._alone = False  # Alt was pressed in PhotoCraft, and nothing else since
        self._since = NEVER  # when it was

    def look(self):
        now, windows = time.monotonic(), self.windows
        x, y, shape = windows.pointer()
        if shape == SUPPRESSED:
            self.pen = now
        found = [windows.state(code) for code in hands.BUTTONS.values()]
        down, tapped = any(one[0] for one in found), any(one[1] for one in found)
        if (down or tapped) and not self._down:  # a tap on a touchpad is mostly over between two looks
            where = windows.under(x, y)
            if where:  # a press on another program's window says nothing about PhotoCraft's keyboard
                self.press, self.on_bar = (now, where, (x, y)), NEVER
            if not down:
                self.released = now
        elif self._down and not down:
            self.released = now
        self._follow(found, windows, x, y, now)
        self._down = down
        alt, f10, escape = [self._struck(code) for code in (ALT, F10, ESC)]
        letters = {code for code in LETTERS if self._struck(code)}
        if letters and windows.main() and not any([windows.state(code)[0] for code in WITH]):
            self._lasso_down = (self._lasso_down or LASSO in letters) and not windows.state(SHIFT)[0]
            self.wrote = now if letters != {LASSO} else self.wrote
        if not windows.front():
            self._alone, self.on_bar, self._lasso_down = False, NEVER, False
            return
        if self._lasso_down and not self._was[LASSO]:
            self.lasso, self._lasso_down = now, False
        if escape:
            self.escaped = now
        if self.on_bar > NEVER and (self._struck(ENTER) or escape):
            self.on_bar = NEVER
        how = "tap" if f10 else self._alt_alone(alt, letters, down or tapped, now)
        if how:
            self.menus = now
            self.on_bar = NEVER if how == "tap" and self.on_bar > NEVER else now
            self._was.pop(ENTER, None)  # only what comes after it leads back

    def _follow(self, buttons, windows, x, y, now):
        """Note the way of the main button while it is down. Nothing is asked for it: the pointer is known already."""
        if self._way is None:
            if self._down or not any(any(one) for one in buttons):
                return
            main = 1 if windows.swapped() else 0
            if not any(buttons[main]) or windows.under(x, y) != "photocraft":
                return
            self._way = [now, [(x, y)], main]
        began, points, main = self._way
        if len(points) < POINTS and max(abs(x - points[-1][0]), abs(y - points[-1][1])) >= STEP:
            points.append((x, y))
        if not buttons[main][0]:
            self.ways, self._way = (*self.ways, Way(began, now, tuple(points)))[-WAYS:], None

    def _struck(self, code):
        """Whether this key went down since the last look, also when it is up again already."""
        (down, tapped), was = self.windows.state(code), self._was.get(code, True)
        self._was[code] = down
        return (down or tapped) and not was

    def _alt_alone(self, struck, letters, pressed, now):
        """How Alt has just led onto the menu bar: "tap", let go soon and with nothing else pressed meanwhile, or "letter",
        which opens a menu; else "". Alt that takes away with the brush or zooms with the wheel, and Alt+Tab, are no such
        thing. ``letters``: those that went down with this look. ``pressed``: a mouse button."""
        windows = self.windows
        if struck:
            self._alone, self._since = True, now
            windows.others()  # they tell of what was pressed before it, too
        if not self._alone:
            return ""
        letter = any(self._was[code] for code in LETTERS) or bool(letters and not struck)
        if pressed or windows.state(CTRL)[0] or windows.others():
            self._alone = False
            return ""
        self._alone = self._was[ALT] and not letter
        if self._alone:
            return ""
        return "letter" if letter else "tap" if now - self._since < TAP_S else ""


class WinToggle:
    """Own the message queue on a small worker, independent of Tk redraws.

    No keyboard hooks. Registration belongs to this thread and is dropped on
    focus loss even if Tk is waiting on a dialog. Never call Tk from here.
    """

    def __init__(self, tether, native=None, hand=None):
        self.tether = tether
        self.api = native or _Windows()
        self.hand = hand or (Hand(hands._Windows(tether)) if native is None else None)
        self.events = queue.SimpleQueue()
        self.stop = threading.Event()
        self.worker = threading.Thread(target=self._run, name="Roodini shortcut", daemon=True)
        self.layout = None
        self.registered = self.safe = False
        self.retry = 0.0
        self.retry_delay = 0.1
        self.epoch = 0
        self.wanted = frozenset()  # names of KEYS, set on Tk's thread (want). The rest is the worker's (_borrow)
        self.taken, self.refused, self.tried = set(), set(), {}
        self.presses = {name: queue.SimpleQueue() for name in (*KEYS, TOOLS)}
        self.tools, self.tools_safe = False, False  # Ctrl+Alt+K is ours now; no letter on this layout
        self.tools_retry = 0.0

    def want(self, name, on):
        """From now on ``name`` of KEYS is Roodini's while PhotoCraft or Roodini is in front, or is given back."""
        if on and name not in self.wanted:
            self.pressed(name)  # forget the presses of an earlier time
        self.wanted = self.wanted | {name} if on else self.wanted - {name}

    def pressed(self, name):
        """Whether ``name`` was pressed since the last question, no longer than a second ago."""
        fresh = False
        while True:
            try:
                when = self.presses[name].get_nowait()
            except queue.Empty:
                return fresh
            fresh = fresh or time.monotonic() - when < 1

    def _borrow(self, wanted):
        """Take the keys that are ``wanted`` now and give the others back, each once it is up: a key that is held down
        repeats, and what has just ended a lasso in PhotoCraft must not close a card as well, nor the other way round."""
        for name in KEYS:
            if name in self.taken:
                if name not in wanted and not self.api.held(name):
                    self.api.give(name)
                    self.taken.discard(name)
                    self._read()  # a last press: left in the queue, it would count for the next time the key is taken
            elif (name in wanted and time.monotonic() >= self.tried.get(name, 0.0)
                    and self.api.held(name) is not True):
                if self.api.take(name):
                    self.taken.add(name)
                    self.refused.discard(name)
                else:
                    self.refused.add(name)
                    self.tried[name] = time.monotonic() + RETRY_S

    def _read(self):
        """Note what was pressed since the last look, and when."""
        for pressed in self.api.messages():
            if pressed is not True:
                self.presses[pressed].put(time.monotonic())
            elif self.tether.focused_thread() and not self.tether.blocked_modifiers():
                self.events.put((self.epoch, time.monotonic()))

    def _borrow_tools(self):
        """Ctrl+Alt+K, as Ctrl+Alt+O below: on a layout where it writes a letter only its left Alt counts, and a program
        that has it already keeps it."""
        if not self.tools_safe:
            if self.tether.sample_tools() is True:
                self.presses[TOOLS].put(time.monotonic())
        elif not self.tools and time.monotonic() >= self.tools_retry:
            self.tools = self.api.register_tools() is True
            self.tools_retry = time.monotonic() + RETRY_S

    def _release_tools(self):
        if self.tools:
            self.api.release_tools()
            self._read()  # a last press: left in the queue, it would count for the next time
        self.tools, self.tools_retry = False, 0.0
        self.tether._k_down = True

    def _release(self):
        if self.registered:
            self.api.release()
            self.registered = False
            # A press may already be queued for the previous foreground window.
            list(self.api.messages())
        self.epoch += 1
        self.layout = None
        self.safe = False
        self.retry = 0.0
        self.retry_delay = 0.1
        self.tether._o_down = True

    def _step(self):
        thread = self.tether.focused_thread()
        layout = self.api.layout(thread) if thread else None
        if self.hand is not None:
            self.hand.look()
        if not thread or layout != self.layout:
            self._release_tools()
            if self.layout is not None or self.registered:
                self._release()
            if not thread:
                self._borrow(())
                return
            self.layout = layout
            self.safe, self.tools_safe = self.api.safe(layout), self.api.safe(layout, _K)
        self._borrow(self.wanted)  # on every layout, so before what a layout decides
        self._borrow_tools()

        if not self.safe:
            # On an AltGr layout, keep the narrow left-Alt-only fallback.
            if self.tether.sample_toggle():
                self.events.put((self.epoch, time.monotonic()))
        elif not self.registered and time.monotonic() >= self.retry:
            # Leave a conflicting registration alone, retry after it may have gone.
            self.registered = self.api.register()
            if not self.registered:
                # The previous foreground owner may still be releasing its key.
                # Recover quickly on focus changes, back off for a real conflict.
                self.retry = time.monotonic() + self.retry_delay
                self.retry_delay = min(2.0, self.retry_delay * 2)
        if self.registered or self.taken or self.tools:
            self._read()

    def poll(self):
        while True:
            try:
                epoch, when = self.events.get_nowait()
            except queue.Empty:
                return False
            if epoch == self.epoch and time.monotonic() - when < 1 and self.tether.focused_thread():
                return True

    def _run(self):
        try:
            while not self.stop.is_set():
                self._step()
                self.stop.wait(0.012 if self.layout else 0.03)
        finally:
            self._release_tools()
            self._release()
            for name in self.taken:
                self.api.give(name)
            self.taken.clear()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=1)
