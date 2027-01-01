# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Client for PhotoCraft's control channel: authenticated JSON lines on 127.0.0.1.

See PhotoCraft's docs/control-protocol.md. The app closes a connection that is
idle for 30 s, so a call after a pause reconnects first.
"""

from __future__ import annotations

import contextlib
import json
import select
import socket
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

IDLE_RECONNECT_S = 20.0  # below the app's 30 s idle limit
# PhotoCraft runs requests from its frame loop. On Wayland a window that is fully covered or
# on a sleeping display draws no frames, so a request waits and is dropped after 60 s with
# "timeout: not run", which is safe to send again. Keep trying this long.
NOT_RUN_PATIENCE_S = 30 * 60.0
LINES = 6  # connections for many small questions at once (ControlClient.each)
# For what an older PhotoCraft cannot do (``unknown``, menu.brushless); the number is photocraft_files.OLDEST.
TOO_OLD = "Update PhotoCraft first: this needs version 0.24 or newer."
# One look and one command in the same frame of PhotoCraft's window (ControlClient.at_once). The list of its menus keeps PhotoCraft at work
# for 1.7 ms: two of them, asked for together with the look, leave 3 ms to send the command in. Measured with 0.25: of 350 looks with a
# command after them all were in one frame; without the two none of 60 was. ``SWIFT_S``: longer than this to send the three, and it is tried again.
HOLDS, HOLDERS, SWIFT_S, ATTEMPTS = "ui.menu.list", 2, 0.0015, 5
LOOKING_S = 0.5  # and not again after so long: with this computer at its limit each time takes as much, and a Keep has fifteen commands
ALONE_S = 60.0  # so long after a refused further connection none is tried


class ControlError(RuntimeError):
    """PhotoCraft refused a request or could not be reached."""


def unknown(err: BaseException) -> bool:
    """Whether PhotoCraft refused because it has no such command: it is older than what was asked of it."""
    return "unknown command" in str(err).casefold()


class NotReached(ControlError):
    """No connection to PhotoCraft came about."""


class _NotRun(Exception):
    """PhotoCraft dropped the request before running it (safe to send again)."""


class ControlClient:
    """One authenticated connection, shared by threads (calls are serialised)."""

    def __init__(self, port: int, token_file: Path, host: str = "127.0.0.1", timeout: float = 180.0) -> None:
        self.host, self.port, self.token_file, self.timeout = host, port, Path(token_file), timeout
        self._sock: socket.socket | None = None
        self._file = None
        self._lock = threading.RLock()
        self._next_id = 0
        self._last = 0.0
        self.together = False  # whether the last ``at_once`` is known to have had both in one frame
        self._beside: list[ControlClient] = []  # further connections, for ``at_once`` alone
        self._alone = 0.0  # until then there are none
        self.on_wait: Callable[[bool], None] | None = None  # told when PhotoCraft stops and resumes answering

    def sequence(self):
        """Keep background polls out of a short sequence of dependent calls.

        Only serializes this client's threads. The editor remains interactive,
        so callers must still check for document changes between writes.
        """
        return self._lock

    # connection -----------------------------------------------------------

    def _connect(self) -> None:
        self.close()
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except OSError as err:
            raise ControlError(f"no control token at {self.token_file}: {err}") from err
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as err:
            raise NotReached(
                f"PhotoCraft is not answering on {self.host}:{self.port}. Start it with the Roodini launcher."
            ) from err
        self._file = self._sock.makefile("rwb")
        reply = self._exchange({"id": "auth", "method": "auth", "params": {"token": token}})
        if not reply.get("ok"):
            raise ControlError(f"PhotoCraft refused the control token: {reply.get('error')}")

    def close(self) -> None:
        for thing in (self._file, self._sock):
            try:
                if thing is not None:
                    thing.close()
            except OSError:
                pass
        self._file = self._sock = None
        beside, self._beside = self._beside, []
        for line in beside:
            line.close()

    def _exchange(self, message: dict[str, Any]) -> dict[str, Any]:
        self._send(message)
        return self._receive()

    def _send(self, message):
        assert self._file is not None
        self._file.write((json.dumps(message) + "\n").encode("utf-8"))
        self._file.flush()

    def _receive(self):
        assert self._file is not None
        line = self._file.readline()
        if not line:
            raise ConnectionError("PhotoCraft closed the control connection")
        self._last = time.monotonic()
        return json.loads(line)

    # calls ------------------------------------------------------------------

    def call(self, method: str, **params: Any) -> Any:
        """Run one control method and return its ``result``; raises ``ControlError``."""
        return self._patiently(method, lambda: self._call_once(method, params))

    def _patiently(self, method: str, once: Callable[[], Any]) -> Any:
        """``once()``, and again as long as PhotoCraft has dropped it before running it."""
        waited_since = None
        try:
            while True:
                try:
                    return once()
                except _NotRun:
                    now = time.monotonic()
                    if waited_since is None:
                        waited_since = now
                        if self.on_wait:
                            self.on_wait(True)
                    if now - waited_since > NOT_RUN_PATIENCE_S:
                        raise ControlError(
                            f"{method}: PhotoCraft did not answer for {NOT_RUN_PATIENCE_S / 60:.0f} minutes"
                        ) from None
        finally:
            if waited_since is not None and self.on_wait:
                self.on_wait(False)

    def _call_once(self, method: str, params: dict[str, Any]) -> Any:
        with self._lock:
            for attempt in (1, 2):
                if self._sock is None or time.monotonic() - self._last > IDLE_RECONNECT_S:
                    self._connect()
                self._next_id += 1
                try:
                    reply = self._exchange({"id": self._next_id, "method": method, "params": params})
                except (OSError, ConnectionError, ValueError) as err:
                    self.close()
                    if attempt == 2:
                        raise ControlError(f"lost the connection to PhotoCraft: {err}") from err
                    continue
                return self._result(method, reply)
        raise ControlError(f"{method}: no reply")

    @staticmethod
    def _result(method: str, reply: dict[str, Any]) -> Any:
        if not reply.get("ok"):
            error = str(reply.get("error"))
            if error.startswith("timeout: not run"):
                raise _NotRun(error)
            raise ControlError(f"{method}: {error}")
        return reply.get("result")

    def at_once(self, decide: Callable[[dict[str, Any]], tuple[str, dict[str, Any]] | None]) -> Any:
        """Look at PhotoCraft, and run what ``decide`` answers to that look (``ui.inspect``) before anybody can click: the answer to it.
        ``decide`` gives (method, params), or None to do nothing; it may be asked more than once, and what it raises is raised.

        PhotoCraft runs most commands in the tab in front, and cannot be told in which one. Between a look and a command lies one frame,
        and a click on another tab in that frame sent the command into the wrong photo. Here both are in one frame: PhotoCraft goes on
        answering as long as another connection asks something, and two of them ask something that takes it a moment. Where that did not
        succeed, which shows before the command is sent, it is tried again; after a few times, and where PhotoCraft gives no further
        connection, the command goes one frame after the look: ``together`` tells. It is never sent twice: its answer may be lost though
        it ran."""
        return self._patiently("ui.inspect", lambda: self._at_once(decide))

    def _at_once(self, decide: Callable[[dict[str, Any]], tuple[str, dict[str, Any]] | None]) -> Any:
        with self._lock:
            self.together, first = False, 0.0
            for left in reversed(range(ATTEMPTS)):
                lines = self._further()
                if not lines:
                    break
                act, holders, asked = lines[0], lines[1:], []
                try:
                    began = time.perf_counter()
                    first = first or began
                    try:
                        self._put("ui.inspect", {})
                        for line in holders:
                            line._put(HOLDS, {})
                            asked.append(line)
                        swift = time.perf_counter() - began < SWIFT_S
                        seen = self._receive()
                    except (OSError, ValueError):  # the look itself: nothing was sent yet
                        self.close()
                        continue
                    wanted = decide(self._result("ui.inspect", seen) or {})
                    if wanted is None:
                        return None
                    if left and not (swift and holders[-1]._waits()) and time.perf_counter() - first < LOOKING_S:
                        continue  # PhotoCraft may have gone on to its next frame

                    def sent(swift: bool = swift, last: ControlClient = holders[-1]) -> None:
                        self.together = swift and last._waits()  # PhotoCraft was still at it when the command had gone

                    return act._only_once(*wanted, sent)
                finally:
                    if not all([line._skip() for line in asked]):  # a PhotoCraft that does not know its menus
                        self._alone = time.monotonic() + ALONE_S
            wanted = decide(self._call_once("ui.inspect", {}) or {})
            return None if wanted is None else self._only_once(*wanted)

    def _further(self) -> list[ControlClient]:
        """The connections for ``at_once`` beside this one, which is ready as well; none where PhotoCraft does not give them."""
        now = time.monotonic()
        if now < self._alone:
            return []
        if self._sock is None or now - self._last > IDLE_RECONNECT_S:
            self._connect()
        if any(line._sock is None or now - line._last > IDLE_RECONNECT_S for line in self._beside) or not self._beside:
            for line in self._beside:
                line.close()
            self._beside = [ControlClient(self.port, self.token_file, self.host, min(self.timeout, 1.5)) for _ in range(1 + HOLDERS)]
            try:
                for line in self._beside:
                    line._connect()
                    line._sock.settimeout(self.timeout)
            except (ControlError, OSError, ValueError, AttributeError):
                for line in self._beside:
                    line.close()
                self._beside, self._alone = [], now + ALONE_S
        return self._beside

    def _put(self, method: str, params: dict[str, Any]) -> None:
        self._next_id += 1
        self._send({"id": self._next_id, "method": method, "params": params})

    def _only_once(self, method: str, params: dict[str, Any], sent: Callable[[], None] | None = None) -> Any:
        """One request that is not sent again when the connection breaks: the command may have run. ``sent()`` is called once it is off."""
        if self._sock is None:
            self._connect()
        try:
            self._put(method, params)
            if sent is not None:
                sent()
            reply = self._receive()
        except (OSError, ValueError) as err:
            self.close()
            raise ControlError(f"lost the connection to PhotoCraft: {err}") from err
        return self._result(method, reply)

    def _waits(self) -> bool:
        """Whether nothing of an answer has come yet."""
        return self._sock is not None and not select.select([self._sock], [], [], 0)[0]

    def _skip(self) -> bool:
        """Read an answer nobody needs. False where it is a refusal."""
        with contextlib.suppress(OSError, AttributeError, ValueError):
            answer = self._file.readline()
            if answer:
                self._last = time.monotonic()
                return len(answer) > 1000 or json.loads(answer).get("ok") is not False
        self.close()
        return True

    def run(self, command: str, **params: Any) -> Any:
        """Run an engine command by id (``engine.execute``)."""
        return self.call("engine.execute", command=command, params=params)

    def each(self, command: str, many: Sequence[dict[str, Any]]) -> list[Any]:
        """The answers to one command that only reads, for each of these parameters and in their order.

        PhotoCraft answers a connection once per frame of its window, so 156 pixels one after another take 2.5 s. As long
        as another connection still asks something it goes on in the same frame: over several they take 0.04 s, also in a
        photo of 24 megapixels with five layers."""

        def part(first: int) -> list[Any]:
            line = ControlClient(self.port, self.token_file, self.host, self.timeout)
            try:
                return [line.run(command, **params) for params in many[first::LINES]]
            finally:
                line.close()

        answers: list[Any] = [None] * len(many)
        with ThreadPoolExecutor(LINES, thread_name_prefix="roodini-each") as pool:
            for first, some in enumerate(pool.map(part, range(LINES))):
                answers[first::LINES] = some
        return answers

    def alive(self) -> bool:
        try:
            self.call("ui.inspect")
            return True
        except ControlError:
            return False
