# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""What Roodini knows about each computer's ComfyUI, for every tool at once.

One link per address. Every request any tool, card or job makes there tells it whether the computer answered
(``comfy_api.watch``), and so does each connection attempt (``comfy_connection`` and the Service's checks). A
link is

- CONNECTING while an attempt runs, and before anything answered,
- READY once something answered and nothing failed since (one failed request alone never flips it),
- NOT_ANSWERING after an attempt that got no answer, 10 s of failing requests, or two refused or closed connections
  at least 3 s apart.

Only a clear stop (refused or closed connections; through a tunnel, closed ones) ends a running job early
(``given_up``): time-outs and a lost tunnel keep the job waiting, as the artist chose, until its own limit or Stop
waiting. Roodini's own engine has no link: its state comes from the warm-up (``tool_state``).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace

from roodini import comfy_api

from . import comfy_connection
from . import setup_words as w

READY, CONNECTING, NOT_ANSWERING = "ready", "connecting", "not answering"
STARTING, NOT_INSTALLED, CLOUD = "starting", "not installed", "cloud"
# Roodini's own engine between "installed" and "ready" (live, round 4: "ready" with no model, and with ComfyUI not
# running while Start the AI engine with PhotoCraft was off): no model for the tool, or nothing that starts it.
NO_MODELS, NOT_RUNNING = "no models", "not running"
# The second line of the Computer bar.
WORDS = {READY: "ready", CONNECTING: "connecting…", NOT_ANSWERING: "not answering", STARTING: "AI is starting",
         NOT_INSTALLED: "not installed", CLOUD: "cloud service", NO_MODELS: "no model yet",
         NOT_RUNNING: "not running"}
DEAD_AFTER = 10.0  # seconds of failing requests, with no answer in between
REFUSED_AFTER = 3.0  # two refused or closed connections at least this far apart
EPISODE_GAP = 60.0  # a new outage, and a new reconnect card, only after being ready this long
CLEAR_STOP = ("refused", "closed")
PROBE_TIMEOUT = 3.0
OWN = "This computer"  # the name Roodini's own engine goes by on the toolbars (names.THIS_COMPUTER)
# Why a computer does not answer, always naming it. These stand where there is no button beside them too, so they name
# none. That Roodini connects by itself is true for each: a tunnel that is gone is opened again (bar.Refresher._reopen).
SENTENCES = {
    "comfyui-off": "ComfyUI is not running on {name}. Start it there, and Roodini connects by itself.",
    "unreachable": "Roodini cannot reach {name}. Check that it is on and connected (a VPN can block it). Roodini keeps "
                   "trying.",
    "no-login": "{name} is there, but this computer may not log in to it (SSH). Choose another computer.",
    "slow": "{name} does not answer. It may be busy, asleep or off the network. Roodini keeps trying.",
    "port-taken": "Another program is using the connection Roodini needs for {name}. Close it, and Roodini connects by "
                  "itself.",
}
MODELS_UNREAD = "{name} answers, but Roodini could not read its models. It tries again in a moment."
NO_ANSWER_NOW = "{name} did not answer just now. Roodini asks again in a moment."  # one look, which may be a hiccup
OWN_SENTENCES = {
    READY: "The AI engine on this computer is ready.",
    STARTING: "The AI engine on this computer is starting. The first start takes about a minute.",
    NOT_INSTALLED: "No AI engine is installed on this computer yet.",
    NOT_ANSWERING: "The AI engine on this computer did not start. See Computer settings.",
    NO_MODELS: "The AI engine on this computer has no model yet. Get one in Settings > Manage models.",
    # outcome's words for the same failure, so the bar and a failed job say one thing. This one is a ComfyUI of the person's own
    # (OWN_OFF is for the engine that Roodini has put here, which it can start itself).
    NOT_RUNNING: "The AI engine on this computer is not running. Start ComfyUI, or let Roodini start it in Computer "
                 "settings.",
}
# In the bar they stand under "This computer": "off" alone was said of the computer, at which somebody was sitting.
OWN_OFF, OFF = "The AI engine on this computer is off.", "AI is off"
RESTS, RESTING = "The AI engine on this computer starts by itself when you use a tool. That takes about half a minute.", "AI is resting"
OWN_NO_TOOL_MODEL = ("The AI engine on this computer has no model for this tool yet. Get one in Settings > Manage "
                     "models.")
OWN_NO_SELECT_MODEL = "Select needs its model on this computer. Get it in Settings > Manage models."
# While the setup of the AI on this computer is under way (setup_words.BAR gives the bar's second line).
SETTING_UP = {"getting": "Roodini is setting up the AI on this computer.", "trying": "Roodini is trying out the AI on this computer. That takes about a minute.",
              "paused": "The setup of the AI on this computer is paused.",
              "stuck": "The setup of the AI on this computer is waiting.", "needs": "The setup of the AI on this computer needs you."}
# The models of each tool on Roodini's own engine (bar.Refresher.look's "models", by capability). Edit's computer is
# Expand's.
TOOL_MODELS = {"generate": ("txt2img",), "edit": ("fill", "expand", "edit"), "remove": ("remove",)}
# Before the toolbars' first look at Roodini's own engine: Roodini is starting, nothing is known yet.
OWN_LOOKING = "Roodini is starting. It is looking for the AI engine on this computer."


class EngineLink:
    """One ComfyUI address, as every request to it found it."""

    def __init__(self, url: str, label: str = "", *, tunnelled: bool = False) -> None:
        self.url = url.rstrip("/")
        self.label = label or self.url
        self.tunnelled = tunnelled
        self.lock = threading.Lock()
        self.answered = 0.0  # monotonic time of the last answer
        self.failed_since = 0.0  # when the first request that failed after the last answer began
        self.failures: list[tuple[float, str]] = []  # (when, kind) since the last answer, the last 20
        self.attempts = 0  # explicit checks running now (begin_attempt)
        self.verdict: tuple[float, bool, float] | None = None  # (started, ok, ended) of the last explicit check
        self.episode = 0
        self._down = False
        self._up_since = 0.0
        comfy_api.watch(self.url, self)

    # what comfy_api tells it ------------------------------------------------------------------

    def seen(self, ok: bool, kind: str, started: float) -> None:
        now = time.monotonic()
        with self.lock:
            if ok:
                self.answered = max(self.answered, now)
                self.failed_since = 0.0
                self.failures.clear()
            elif started >= self.answered:  # a request that began before the last answer says nothing new
                if not self.failures:
                    self.failed_since = started
                self.failures.append((now, kind or "other"))
                del self.failures[:-20]

    def given_up(self) -> bool:
        return self.dead()

    # explicit checks ----------------------------------------------------------------------------

    def begin_attempt(self) -> float:
        with self.lock:
            self.attempts += 1
            return time.monotonic()

    def end_attempt(self, started: float, ok: bool) -> None:
        with self.lock:
            self.attempts = max(0, self.attempts - 1)
            self.verdict = (started, bool(ok), time.monotonic())

    def failed_lately(self, within: float) -> bool:
        """Whether a failure was heard at most ``within`` seconds ago (a request, a check or a connection attempt)."""
        found = comfy_connection.outcome(self.url)
        times = [found.get("ended", 0.0)] if found and not found.get("ok") else []
        with self.lock:
            if self.failures:
                times.append(self.failures[-1][0])
            if self.verdict and not self.verdict[1]:
                times.append(self.verdict[2])
        return bool(times) and time.monotonic() - max(times) <= within

    # what it says -------------------------------------------------------------------------------

    def failing(self) -> bool:
        """Whether a request has failed since the last answer."""
        with self.lock:
            return bool(self.failures)

    def evidence(self) -> bool:
        """Whether anything was heard from or about the computer yet."""
        with self.lock:
            heard = bool(self.answered or self.failures or self.verdict or self.attempts)
        return heard or comfy_connection.attempting(self.url) or comfy_connection.outcome(self.url) is not None

    def state(self, now: float | None = None) -> str:
        now = time.monotonic() if now is None else now
        found, busy = comfy_connection.outcome(self.url), comfy_connection.attempting(self.url)
        with self.lock:
            state = self._state(found, busy)
            self._note(state, now)
            return state

    def _state(self, found: dict | None, busy: bool) -> str:
        if self.attempts or busy:
            return CONNECTING
        tried = [self.verdict[:2]] if self.verdict else []
        if found:
            tried.append((found.get("started", 0.0), bool(found.get("ok"))))
        if any(not ok and self.answered < started for started, ok in tried):
            return NOT_ANSWERING  # the last attempt got no answer at all
        if self.failures and (self.failures[-1][0] - self.failed_since >= DEAD_AFTER or self._clear_stop()):
            return NOT_ANSWERING
        return READY if self.answered else CONNECTING

    def _tail(self) -> list[tuple[float, str]]:
        """The refused or closed failures after the last failure of another kind, oldest first."""
        tail = []
        for when, kind in reversed(self.failures):
            if kind not in CLEAR_STOP:
                break
            tail.append((when, kind))
        return tail[::-1]

    def _clear_stop(self) -> bool:
        tail = self._tail()
        return len(tail) >= 2 and tail[-1][0] - tail[0][0] >= REFUSED_AFTER

    def _note(self, state: str, now: float) -> None:
        """Count each outage once: a new episode the first time, or after being ready EPISODE_GAP since the last."""
        if state == NOT_ANSWERING:
            if not self._down and (not self.episode or (self._up_since and now - self._up_since >= EPISODE_GAP)):
                self.episode += 1
            self._down, self._up_since = True, 0.0
        elif state == READY and (self._down or not self._up_since):
            self._down, self._up_since = False, now

    def dead(self) -> bool:
        """Whether a running job should stop waiting: not answering, and ComfyUI clearly stopped (refused or closed
        connections; through a tunnel, closed ones, so the tunnel still listens)."""
        if self.state() != NOT_ANSWERING:
            return False
        with self.lock:
            if not self._clear_stop():
                return False
            return not self.tunnelled or all(kind == "closed" for _when, kind in self._tail())

    def tunnel_gone(self) -> bool:
        """Whether nothing listens any more where the computer's tunnel was: only a new ssh reaches it then. Never while
        something does, as a busy computer and the tunnel of a second Roodini do: those answer again by themselves."""
        if not self.tunnelled or comfy_connection.tunnel_alive(self.url):
            return False
        with self.lock:
            return bool(self.failures) and self.failures[-1][1] == "refused"

    def away(self) -> bool:
        """Whether it stopped answering and has not answered since, also while Roodini tries to connect again."""
        return self.state() != READY and self._down

    def cause(self) -> str:
        """Why it does not answer: a key of SENTENCES."""
        found = comfy_connection.outcome(self.url)
        with self.lock:
            kind = self.failures[-1][1] if self.failures else ""
            last = self.failures[-1][0] if self.failures else 0.0
            answered = self.answered
        told = found and not found.get("ok") and found.get("cause") and answered < found.get("started", 0.0)
        if told and found.get("ended", 0.0) >= last:
            cause = found["cause"]  # the attempt came after the last failed request: it knows best
        elif told and found["cause"] == "no-login":
            cause = "no-login"  # its tunnel never came, so a look that was refused knows no better
        elif kind == "refused":
            cause = "unreachable" if self.tunnelled else "comfyui-off"  # through a tunnel: the tunnel is gone
        elif kind == "closed":
            cause = "comfyui-off"
        elif kind == "unreachable":
            cause = "unreachable"
        elif told:
            cause = found["cause"]
        else:
            cause = "slow"
        return cause if cause in SENTENCES else "slow"

    def sentence(self, state: str | None = None) -> str:
        state = state or self.state()
        if state == READY:
            return f"{self.label} is ready."
        if state == CONNECTING:
            return f"Connecting to {self.label}…"
        return SENTENCES[self.cause()].format(name=self.label)

    def quiet(self, now: float | None = None) -> float:
        """Seconds since the computer stopped answering (0 while it answers)."""
        now = time.monotonic() if now is None else now
        with self.lock:
            return max(0.0, now - self.failed_since) if self.failures else 0.0

    def probe(self, timeout: float = PROBE_TIMEOUT) -> bool:
        """One quick look, which every tool's light follows: is the port open, does /system_stats answer. It also
        notes the ComfyUI version, for Cancel's stop of one prompt. Never raises."""
        client = comfy_api.ComfyClient(self.url, timeout=timeout)
        try:
            if not client._loopback_port_open():
                return False
            stats = client.system_stats()
        except Exception:  # noqa: BLE001 - the failure already reached this link through comfy_api
            return False
        system = (stats or {}).get("system") if isinstance(stats, dict) else None
        comfy_api.note_version(self.url, (system or {}).get("comfyui_version") if isinstance(system, dict) else None)
        return True


_LINKS: dict[str, EngineLink] = {}
_LOCK = threading.Lock()


def link_for(url: str, label: str = "", *, tunnelled: bool = False) -> EngineLink:
    """The one link of ``url``, made the first time it is asked for."""
    key = url.rstrip("/")
    with _LOCK:
        link = _LINKS.get(key)
        if link is None:
            link = _LINKS[key] = EngineLink(key, label, tunnelled=tunnelled)
        else:
            link.label = label or link.label
            link.tunnelled = link.tunnelled or tunnelled
        return link


def known(url: object) -> EngineLink | None:
    """The link of ``url`` if one was made, else None (menus never make one)."""
    if not isinstance(url, str):
        return None
    with _LOCK:
        return _LINKS.get(url.rstrip("/"))


def for_app(app) -> EngineLink | None:
    """The link of a remote app's computer. None for Roodini's own engine and for Select's local engine, which starts
    when Select needs it."""
    settings = getattr(app, "settings", None)
    if getattr(settings, "remote_fibo", False) is not True or getattr(app, "selection_helper", False) is True:
        return None
    url = getattr(settings, "url", None)
    if not isinstance(url, str) or not url:
        return None
    source = getattr(app, "source", None)  # a RoutedApp's own source
    if source is None:
        try:
            from roodini.sources import get_source

            source = get_source(settings.fibo_source, getattr(settings, "comfy_servers", ()))
        except Exception:  # noqa: BLE001 - an unknown source is reached as a direct address
            source = None
    alias = getattr(source, "ssh_alias", None)
    try:
        label = app.source_label()
    except Exception:  # noqa: BLE001
        label = ""
    if not isinstance(label, str) or not label:
        label = getattr(source, "label", "") if isinstance(getattr(source, "label", ""), str) else ""
    return link_for(url, label or url, tunnelled=isinstance(alias, str) and bool(alias))


def connecting(service) -> str:
    """The computer a connection check is connecting to while only that keeps Roodini busy, else ""."""
    try:
        name = service.connecting()
    except Exception:  # noqa: BLE001 - an older service
        return ""
    return name if isinstance(name, str) else ""


def mark(url: object) -> str:
    """What a computer list says beside a name: " · on", " · no answer", or "" when not known."""
    link = known(url)
    if link is None:
        return ""
    state = link.state()
    return " · on" if state == READY else " · no answer" if state == NOT_ANSWERING else ""


@dataclass(frozen=True)
class Computer:
    """The computer one tool runs on, as the toolbars and cards tell it."""

    state: str
    words: str  # the second line of the Computer bar
    sentence: str  # what to say about it: the tooltip, a disabled button's reason, the reconnect card
    name: str
    key: str = ""  # the link's address, or "own", "helper", "cloud:<provider>"
    episode: int = 0
    quiet: float = 0.0
    live: bool = True  # whether a job on this computer may start now
    remote: bool = False
    tone: str = ""  # the state whose colour and mark the Computer bar shows, where that is not ``state``
    setup: str = ""  # the key of setup_words.BAR while the setup is under way
    startable: bool = False  # Roodini's own engine is off, and starts when somebody presses Start (canvas_start.start_engine)


def startable(app) -> bool:
    """Whether the engine of ``app`` is the one Roodini has put on this computer, so that Roodini may start it when asked. A ComfyUI of
    the person's own is theirs to start: they know with which options, and whether it runs elsewhere already."""
    try:
        return isinstance(app.server.own_engine(), dict)
    except Exception:  # noqa: BLE001 - not known: then nothing is offered
        return False


def _seen_since(service, facts: dict) -> bool:
    """Whether what the toolbars saw of the engine is from after its last start: a look from before it says "off" of one that runs."""
    since, asked = getattr(service, "engine_since", 0.0), facts.get("asked")
    return not isinstance(since, float) or not isinstance(asked, float) or asked >= since


def tool_state(service, mode: str, facts: dict | None = None, *, cloud: str = "") -> Computer:
    """The computer of one tool. ``mode`` is generate, select, edit (also Expand) or remove; ``facts`` the toolbars'
    facts of that tool (bar.Refresher), ``{}`` before its first look and None when not known; ``cloud`` a provider's
    name when a cloud model is picked."""
    if cloud:
        return Computer(CLOUD, WORDS[CLOUD], f"{cloud} runs this tool in the cloud.", cloud, "cloud:" + cloud)
    try:
        app = service.app_for(mode)
    except Exception:  # noqa: BLE001 - a service without routes
        app = getattr(service, "app", None)
    unread = isinstance(facts, dict) and not facts  # the toolbars have not looked yet (bar.Refresher.get)
    facts = facts if isinstance(facts, dict) else {}
    link = for_app(app)
    if link is None and facts.get("remote") and mode != "select":
        # A remote computer without an address of its own here: its facts alone say whether it answered.
        try:
            name = app.source_label()
        except Exception:  # noqa: BLE001
            name = ""
        name = name if isinstance(name, str) and name else "The computer"
        down = bool(facts.get("error") or facts.get("stale")) or facts.get("comfy_ok") is False
        state = NOT_ANSWERING if down else READY
        sentence = SENTENCES["slow"].format(name=name) if down else f"{name} is ready."
        return Computer(state, WORDS[state], sentence, name, "remote:" + name, live=not down, remote=True)
    if link is None:
        return _own(service, app, mode, facts, unread=unread)
    state = link.state()
    error = bool(facts.get("error") or facts.get("stale"))
    fresh = bool(facts) and not facts.get("cached") and not error and facts.get("comfy_ok") is not False
    if mode != "select" and state == CONNECTING and not link.evidence():
        # Nothing heard from the computer itself yet: the tool's facts, read from it, say what is known.
        if fresh:
            state = READY
        elif facts.get("remote") and (error or facts.get("comfy_ok") is False):
            state = NOT_ANSWERING
    if mode != "select" and state == READY and facts.get("cached"):
        state = CONNECTING  # it answers, but its models have not been read since Roodini started
    live = state == READY and (mode == "select" or fresh)
    words, tone = WORDS[state], ""
    if state == READY and not live:
        sentence = (NO_ANSWER_NOW if link.failing() else MODELS_UNREAD).format(name=link.label)
        words, tone = WORDS[CONNECTING], CONNECTING  # "ready" stood beside that sentence: "Which one is true?"
    else:
        sentence = link.sentence(state)
    return Computer(state, words, sentence, link.label, link.url, link.episode,
                    link.quiet() if state == NOT_ANSWERING else 0.0, live, True, tone)


def _no_model(facts: dict, mode: str) -> str:
    """Why Roodini's own engine cannot run ``mode`` for want of a model, from the toolbars' facts, or "" (it has
    one, or its models were not read)."""
    if mode == "select":  # only a model that was looked for and is not there (bar.Refresher._select_model)
        return OWN_NO_SELECT_MODEL if facts.get("select_model") is False else ""
    models = facts.get("models")
    if facts.get("comfy_ok") is not True or not isinstance(models, dict) or mode not in TOOL_MODELS:
        return ""
    if not any(models.values()):
        # Select's model is never among the tools' models: with it installed, the engine has a model, not one for
        # this tool (live, round 4 follow-up: "has no model yet" with Select's model there).
        selects = any(isinstance(row, dict) and row.get("installed") and "select" in (row.get("capabilities") or ())
                      for row in facts.get("rows") or ())
        return OWN_NO_TOOL_MODEL if selects else OWN_SENTENCES[NO_MODELS]
    return "" if any(models.get(kind) for kind in TOOL_MODELS[mode]) else OWN_NO_TOOL_MODEL


def _own(service, app, mode: str, facts: dict, *, unread: bool = False) -> Computer:
    """``_own_engine``. While the setup of the AI on this computer is under way the Computer bar says how far it is, calmly, and in
    amber only when it needs the person. What a tool can do now stays as it is, and so does what keeps it from working beside the
    setup: an engine that Roodini is not to start."""
    from .setup_run import Setup

    found, setup = _own_engine(service, app, mode, facts, unread=unread), getattr(service, "setup", None)
    key = setting_up(setup) if isinstance(setup, Setup) and found.key == "own" else ""
    if not key:
        return found
    sentence = f"{SETTING_UP[key]} {found.sentence}" if found.state == NOT_RUNNING else SETTING_UP[key]
    return replace(found, words=setup.bar_line(), sentence=sentence, tone=NOT_ANSWERING if key == "needs" else STARTING, setup=key)


def setting_up(setup) -> str:
    """Where the setup of the AI on this computer stands (a key of SETTING_UP), "" when it is over or nobody asked for one."""
    line = setup.bar_line()
    return next((k for k in SETTING_UP if line and line.startswith(w.BAR[k].partition(" ·")[0])), "")


def _own_engine(service, app, mode: str, facts: dict, *, unread: bool = False) -> Computer:
    """Roodini's own engine, or Select's local engine: its state from the warm-up, never a network look. ``unread``:
    the toolbars have not looked at it yet, so it says that Roodini is starting rather than "ready". "Ready" only for
    an engine that has a model for the tool and runs, or that Roodini starts when a job needs it: NO_MODELS without
    one (a job may still run a patch without AI), NOT_RUNNING when the toolbars found it stopped where Roodini does not
    start it (the facts' "running", bar.Refresher.look)."""
    if getattr(app, "selection_helper", False) is True:
        # One name for each thing (round 4 #29): it is this computer, as the computer lists say.
        return Computer(READY, WORDS[READY], "Select's AI engine on this computer starts when Select needs it.", OWN,
                        "helper")
    engine = getattr(service, "engine", "")
    engine = engine if isinstance(engine, str) else ""
    if facts.get("comfy_ok") is False and not facts.get("remote"):
        state = NOT_INSTALLED
    elif engine == "starting":
        state = STARTING
    elif engine not in ("", "ready"):
        state = NOT_ANSWERING  # the warm-up failed; a job tries to start it again
    elif unread and engine == "":
        # The first look (which may take some seconds where no engine is installed) has not ended: never "ready".
        return Computer(STARTING, WORDS[STARTING], OWN_LOOKING, OWN, "own")
    elif missing := _no_model(facts, mode):
        return Computer(NO_MODELS, WORDS[NO_MODELS], missing, OWN, "own")
    elif facts.get("running") is False and _seen_since(service, facts):
        if facts.get("startable") is True:
            return Computer(NOT_RUNNING, OFF, OWN_OFF, OWN, "own", live=False, startable=True)
        state = NOT_RUNNING  # a job would fail at once: it waits, as for a computer that does not answer
    elif facts.get("resting") is True and _seen_since(service, facts):
        return Computer(READY, RESTING, RESTS, OWN, "own")
    else:
        state = READY
    return Computer(state, WORDS[state], OWN_SENTENCES[state], OWN, "own",
                    live=state not in (NOT_INSTALLED, NOT_RUNNING))


def _reset() -> None:
    """Forget every link (tests)."""
    with _LOCK:
        for url in list(_LINKS):
            comfy_api.watch(url, None)
        _LINKS.clear()
