# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Queue Ctrl+Alt+O only while our editor or its floating controls are active, and F1 and Esc for the moments in which
Roodini has a use for them (``KEYS``)."""

from __future__ import annotations

import ctypes as c
import queue
import sys
import threading
import time
from ctypes import wintypes as w

_HOTKEY = 0x0312  # WM_HOTKEY
_ID = 0x524F  # "RO": this program's own hotkey id (OpenFill's was 0x4F46); the keys stay Ctrl+Alt+O
_O = 0x4F
_NOREPEAT = 0x4000
_MODIFIERS = _NOREPEAT | 0x0002 | 0x0001  # MOD_NOREPEAT | CONTROL | ALT
# The keys Roodini borrows (Tether.want): (the hotkey's id, the virtual key). Without modifiers, so Shift+F1 and the
# like stay with the window in front. No keyboard layout writes anything with them.
KEYS = {
    "help": (0x5248, 0x70),  # "RH", F1: while a hint shows that has a section in the guide
    "escape": (0x5245, 0x1B),  # "RE", Esc: while Pick takes the clicks on the picture
}
RETRY_S = 2.0  # a key Windows refused (another program has it) is asked for again after this while it is wanted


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

    def safe(self, layout):
        # Never reserve AltGr+O on a layout which uses it for text or dead keys.
        # Bit 2 prevents ToUnicodeEx from changing the user's keyboard state.
        if not layout or sys.getwindowsversion().build < 14393:
            return False
        keys = (c.c_ubyte * 256)()
        for k in (0x11, 0xA2, 0x12, 0xA5):
            keys[k] = 0x80
        out = c.create_unicode_buffer(8)
        for caps in (0, 1):
            keys[0x14] = caps
            n = self.user.ToUnicodeEx(_O, 0, keys, out, len(out), 4, layout)
            if n < 0 or (n > 0 and any(ord(ch) >= 32 for ch in out[:n])):
                return False
        return True

    def register(self):
        return bool(self.user.RegisterHotKey(None, _ID, _MODIFIERS, _O))

    def release(self):
        self.user.UnregisterHotKey(None, _ID)

    def take(self, name):
        """Have one of KEYS sent here instead of to the window in front. False when Windows refuses."""
        code, key = KEYS[name]
        return bool(self.user.RegisterHotKey(None, code, _NOREPEAT, key))

    def give(self, name):
        self.user.UnregisterHotKey(None, KEYS[name][0])

    def held(self, name):
        return bool(self.user.GetAsyncKeyState(KEYS[name][1]) & 0x8000)

    def messages(self):
        """What was pressed: True for Ctrl+Alt+O, else the name of the borrowed key."""
        message = w.MSG()
        while self.user.PeekMessageW(c.byref(message), None, _HOTKEY, _HOTKEY, 1):
            pressed = message.wParam, (message.lParam >> 16) & 0xFFFF
            if pressed == (_ID, _O):
                yield True
            else:
                yield from (name for name, key in KEYS.items() if key == pressed)


class WinToggle:
    """Own the message queue on a small worker, independent of Tk redraws.

    No keyboard hooks. Registration belongs to this thread and is dropped on
    focus loss even if Tk is waiting on a dialog. Never call Tk from here.
    """

    def __init__(self, tether, native=None):
        self.tether = tether
        self.api = native or _Windows()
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
        self.presses = {name: queue.SimpleQueue() for name in KEYS}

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
        repeats, and the window in front would take the next Esc or F1 for its own."""
        for name in KEYS:
            if name in self.taken:
                if name not in wanted and not self.api.held(name):
                    self.api.give(name)
                    self.taken.discard(name)
                    self._read()  # a last press: left in the queue, it would count for the next time the key is taken
            elif name in wanted and time.monotonic() >= self.tried.get(name, 0.0):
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
        if not thread or layout != self.layout:
            if self.layout is not None or self.registered:
                self._release()
            if not thread:
                self._borrow(())
                return
            self.layout = layout
            self.safe = self.api.safe(layout)
        self._borrow(self.wanted)  # on every layout, so before what a layout decides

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
        if self.registered or self.taken:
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
            self._release()
            for name in self.taken:
                self.api.give(name)
            self.taken.clear()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=1)
