# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""PhotoCraft's tool, lent to Roodini: the one that does nothing while Pick is on (``live_rules.IDLE``), or its
Selection Brush for Paint. The artist's own tool is noted first, also in ``lent-tool.json``, and comes back afterwards.
A tool the artist chose meanwhile in PhotoCraft stays, whatever is noted.

PhotoCraft remembers the Selection Brush as the tool of the letter L. So the lasso that was there before is noted too,
and chosen for a moment on the way back. A brush that nobody has asked for (``offered``) leaves them that letter also while
they have it: with it in the hand PhotoCraft's L changes nothing, and whoever pressed Remove, L and drew an outline got a
band of pink (``own_letter``).

A change of the tool drops a transform that is under way in PhotoCraft, and a crop that is not applied yet. So the tool
is neither lent nor given back before that is over. Below, "transform" stands for both."""

from __future__ import annotations

import contextlib
import json
import threading
import time
from pathlib import Path

from .control import TOO_OLD, ControlError
from .live_rules import IDLE
from .menu import brushless, facts_of

FILE = "lent-tool.json"  # the artist's tool while it is away, for the next session where this one ends without it
BRUSH = "SelectionBrush"
BRUSHES = ("add", "subtract")
LASSOS = (BRUSH, "Lasso", "PolygonLasso", "MagneticLasso")  # the tools of the letter L
GROUPS = "groupTools"  # the preference that lists the tools used last, the newest first
# The tools whose menu the right button opens on the picture. With the others it opens nothing, or the brush picker:
# the click that closes that one paints as well, and the artist may have set the button to erase with the brush.
MENUS = frozenset({
    "Move", "Frame", "RectMarquee", "EllipseMarquee", "SingleRowMarquee", "SingleColumnMarquee", "Lasso",
    "PolygonLasso", "MagneticLasso", "MagicWand", "QuickSelection", "ObjectSelection", "Eyedropper",
    "ColorSampler", "Count", "Type", "VerticalTypeMask", "Hand", "Zoom", "Patch", "ContentAwareMove",
    "PaintBucket", "Pen", "FreeformPen", "CurvaturePen", "AddAnchorPoint", "DeleteAnchorPoint", "ConvertPoint",
    "PathSelection", "DirectSelection", "Rectangle", "Triangle", "Star", "Line"})
PAUSE = 0.25  # s between two looks at a PhotoCraft that has something open: its tool is lent after that
# PhotoCraft tells of a transform in its menus alone (``ui.menu.list``): they offer none of these then. At other times
# they offer one of them at least, whatever the picture is like.
AT_REST = ("file.export.shareJpg", "file.export.saveForWebLegacy", "edit.freeTransformCopy",
           "select.transformSelection")
OFTEN, RARELY = 1.0, 5.0  # s between two questions for its menus (50 ms): its task bar is away; is there
LEAVING = 1.0  # s that Roodini waits for PhotoCraft when it closes
LATE = 5.0  # s in which the tool that does nothing can turn up again after Pick: a letter that is let go brings it
NO_TOOL = "This PhotoCraft does not tell which tool is on."


class LentTool:
    """``Service.lent``. Any thread may call it; one worker of its own makes the newest wish so."""

    use: str  # "", "pick", "add", "subtract": what PhotoCraft's tool is lent for now
    refused: bool  # this PhotoCraft does not know the tool that does nothing
    transforming: str  # PhotoCraft's tool while a wish waits for the end of a transform there, else ""
    # The artist's own tool that was put back last, and when (time.monotonic()); "" where another one was there by then.
    given: tuple[str, float]
    asked: float  # when PhotoCraft was asked last whether something is being transformed (time.monotonic())
    # Set for the next ``take``: that brush comes without a press on its button. The tools that stay in the hand instead,
    # where the artist has taken one of them this very moment.
    offered: frozenset = frozenset()
    unasked = False  # the brush they have now came like that

    def __init__(self, client, profile=None, busy=lambda: False, log=None):
        self.client, self.busy, self.log = client, busy, log
        self.path = Path(profile) / FILE if isinstance(profile, (str, Path)) else None
        self.use, self.refused = "", False
        self.given = "", float("-inf")
        self.theirs: dict = {}  # {"tool": the artist's own, "letter": the tool of the letter L before the brush}
        self._lock = threading.RLock()  # one change of the tool at a time
        self._guard, self._news = threading.Lock(), threading.Event()  # of the newest wish
        self._wish, self._worker = None, None
        self._read = False  # the file of an earlier session
        self._due = False  # the tool could not be given back: a later look tries again
        self._late = "", 0.0
        self.transforming, self.asked = "", float("-inf")
        self._next = float("-inf")  # when PhotoCraft's menus may be asked again
        self._shown, self._then = None, ""  # what PhotoCraft showed at that question; its tool in the last transform

    # what others ask for --------------------------------------------------------------------------------------

    def want(self, use: str, then=None) -> None:
        """Lend PhotoCraft's tool for ``use``, or give it back (""). ``then(error)`` is told on the worker's thread, ""
        when it is so; not when a newer wish took this one's place."""
        self._ask((lambda: self._lend(use)) if use else self._return, then)

    def take(self, use: str) -> None:
        """The same at once, in the caller's thread; raises. For canvas_actions.run_editor."""
        offered, self.offered = self.offered, frozenset()
        with self._guard:
            self._wish, self.transforming = None, ""  # what was wished before is over
        if use:
            self._lend(use, wait=False, offered=offered)
        elif self._return() is False:
            self.want("")

    def own_letter(self) -> None:
        """They have pressed L while they have a brush that they have not asked for: they get their lasso, for good. Not where
        something is wished already: whoever did that waits to hear of it (``want``)."""
        if self._wish is None:
            self._ask(self._give_lasso, None)

    def menu(self, at, then=None) -> None:
        """The artist's own tool, one of MENUS, and its menu, at this point of PhotoCraft's window. ``want("pick")``
        lends the tool again once the menu is gone."""
        self._ask(lambda: self._open_menu(at), then)

    def settle(self, then) -> None:
        """``then("")`` once nothing is being transformed in PhotoCraft. Its tool stays as it is."""
        self._ask(lambda: not self._transforms(self._look()), then)

    def hurry(self) -> None:
        """Something may have ended the transform that the newest wish waits for."""
        self._next = float("-inf")
        self._news.set()

    def end(self) -> None:
        """Roodini closes: the artist's tool comes back, within a second. Never raises. Where PhotoCraft is gone, or
        something is being transformed there, the file mends it at the next start."""
        with self._guard:
            self._wish = None
        if not (self.use or self.theirs):
            return

        def back():
            try:
                self._return()
            except Exception as err:  # noqa: BLE001 - PhotoCraft is closing too
                self._say("the artist's tool did not come back yet: %s", err)

        thread = threading.Thread(target=back, daemon=True, name="Roodini tool back")
        thread.start()
        thread.join(LEAVING)

    def watch(self, ui) -> None:
        """Each regular look at PhotoCraft (menu.Watcher.on_ui): mends what an earlier session left, and what could not
        be given back before."""
        if not isinstance(ui, dict):
            return
        if self._load():
            self._due = True
        tool, until = self._late
        if tool and time.monotonic() >= until:
            self._late = "", 0.0
        elif tool and ui.get("tool") == IDLE and not self.use:
            self._late, self.theirs, self.use, self._due = ("", 0.0), {"tool": tool}, "pick", True
        if self._due and self._wish is None and not self.busy():
            self._due = False
            self.want("")

    # the worker ------------------------------------------------------------------------------------------------

    def _ask(self, step, then):
        with self._guard:
            self._wish, self._then = (step, then), ""  # ``transforming`` stays until PhotoCraft says otherwise
            self._news.set()
            if self._worker is None:
                self._worker = threading.Thread(target=self._work, daemon=True, name="Roodini lent tool")
                self._worker.start()

    def _work(self):
        while True:
            with self._guard:
                wish = self._wish
                if wish is None:
                    self._worker = None
                    return
                self._news.clear()
            step, then = wish
            error, done = "", True
            try:
                with self._lock:
                    if self._wish is not wish:
                        continue  # ``take`` or ``end`` came first: nothing is lent after them
                    done = step()
            except Exception as err:  # noqa: BLE001 - told to whoever asked
                error, self.transforming = str(err) or type(err).__name__, ""
                self._say("PhotoCraft's tool: %s", error)
            if done is False:  # not yet: something is open in PhotoCraft
                self._news.wait(PAUSE)
                continue
            with self._guard:
                if self._wish is not wish:
                    continue
                self._wish = None
            if then is not None:
                try:
                    then(error)
                except Exception as err:  # noqa: BLE001 - the windows may be closing
                    self._say("PhotoCraft's tool: %s", err)

    # the steps, one at a time ----------------------------------------------------------------------------------

    def _look(self):
        ui = self.client.call("ui.inspect")
        if not isinstance(ui, dict) or not isinstance(ui.get("tool"), str):
            raise ControlError(NO_TOOL)
        return ui

    def _set(self, tool):
        self.client.call("ui.set", tool=tool)

    def _transforms(self, ui):
        """Whether something is being transformed in PhotoCraft, of which ``ui`` is a fresh look. While it lasts its
        menus are asked again when a look shows a step or another task bar, which has other buttons at rest, and else
        now and then."""
        if "document" in ui and ui["document"] is None:  # no picture is open
            self.transforming = ""
            return False
        bar, now = (ui.get("taskBar") or {}).get("rect"), time.monotonic()
        size = (round(bar[2] - bar[0]), round(bar[3] - bar[1])) if bar else None  # a scroll or a zoom only moves it
        shown = (ui.get("document") or {}).get("revision"), size
        if self.transforming and shown == self._shown and now < self._next:
            self._then = self.transforming
            return True
        self._shown, self.asked, self._next = shown, now, now + (RARELY if size else OFTEN)
        try:
            offered = _offered(self.client.call("ui.menu.list"))
        except ControlError as err:
            if "unknown" not in str(err):
                raise
            offered = {}  # an older PhotoCraft
        told = [offered[item] for item in AT_REST if item in offered]
        self.transforming = ui["tool"] if told and not any(told) else ""
        self._then = self.transforming or self._then
        return bool(self.transforming)

    def _is_lent(self, tool):
        """Whether ``tool``, PhotoCraft's now, is the one it has from Roodini."""
        return tool == (IDLE if self.use == "pick" else BRUSH if self.use in BRUSHES else None)

    def _lend(self, use, wait=True, offered=frozenset()):
        """False: not yet, a menu or a dialog of PhotoCraft's is open or something is unfinished there. Nor where the
        artist chose another tool in the middle of a transform: then Pick goes off (live_rules.Turn)."""
        if use == "pick" and self.refused:
            raise ControlError(f"unknown tool `{IDLE}`")
        with self._lock:
            self._load()  # before it is written anew
            ui = self._look()
            tool = ui["tool"]
            if use in BRUSHES and brushless(ui):
                raise ControlError(TOO_OLD)  # it is not asked for the brush: PhotoCraft would say so in orange
            if wait and (ui.get("dialogs") or facts_of(ui)["menuOpen"] or self._transforms(ui)
                         or self._then not in ("", tool)):
                return False
            before, still = (self.use, dict(self.theirs)), self._is_lent(tool)
            if tool in offered and not still:  # so nothing is lent any more
                self.use, self.theirs = "", {}
                self._save("")
                return True
            if not still or not self.theirs:  # the artist's own, also one chosen while another was lent
                self.theirs = {} if tool == (IDLE if use == "pick" else BRUSH) else {"tool": tool}
            try:
                if use == "pick":
                    self._letter_back()  # the brush was lent until now
                    self._save(use)
                    if tool != IDLE:
                        self._set(IDLE)
                else:
                    if "tool" in self.theirs and "letter" not in self.theirs:
                        self.theirs["letter"] = self._lasso()
                    self._save(use)
                    # Never the ordinary Brush or Eraser, which change artwork.
                    self.client.run("tools.select.selectionBrush")
                    self.client.call("ui.set", selectionBrush={"mode": use})
                    if offered:
                        self._letter_first()
            except ControlError as err:
                self.refused = self.refused or (use == "pick" and "unknown tool" in str(err))
                self.use, self.theirs = before
                self._save(self.use)
                raise
            self.unasked = use in BRUSHES and bool(offered or (self.unasked and still))
            self.use, self._late = use, ("", 0.0)
            return True

    def _return(self):
        """The artist's own tool, where a fresh look still shows the one Roodini lent it for. False: not yet, something
        is being transformed with that one."""
        with self._lock:
            if not (self.use or self.theirs):
                return None
            try:
                ui, own = self._look(), self.theirs.get("tool")
                self.given = "", time.monotonic()
                tool = ui["tool"]
                if own and self._is_lent(tool):
                    if self._transforms(ui):
                        return False
                    self._letter_back()
                    self.given = own, time.monotonic()  # before a look can show it
                    self._set(own)
                elif own and self.use == "pick":
                    # Another tool: the artist's choice, or a letter they hold, which gives this one back when it is up.
                    self._late = own, time.monotonic() + LATE
            except Exception:
                self._due = True
                raise
            self.use, self.theirs = "", {}
            self._save("")
            return True

    def _give_lasso(self):
        """False: not yet, something is being transformed with the brush in the hand."""
        with self._lock:
            lasso = self.theirs.get("letter", BRUSH)
            if self.use not in BRUSHES or not self.unasked or lasso == BRUSH:
                return True
            ui = self._look()
            if ui.get("dialogs") or facts_of(ui)["menuOpen"]:
                return True  # it was written into that, which has opened a moment ago
            if self._is_lent(ui["tool"]):
                if self._transforms(ui):
                    return False
                self._set(lasso)
            self.use, self.theirs, self.given = "", {}, ("", time.monotonic())
            self._save("")
            return True

    def _open_menu(self, at):
        with self._lock:
            own = self.theirs.get("tool")
            if self.use != "pick" or not own:
                raise ControlError(NO_TOOL)
            self._set(own)
            self.client.call("ui.click", x=at[0], y=at[1], button="right")

    def _used(self):
        """The tools used last, the newest first; [] where PhotoCraft does not tell."""
        try:
            tools = self.client.run("prefs.get", path=GROUPS)
        except ControlError:
            return []
        tools = tools.get("value") if isinstance(tools, dict) else tools
        return tools if isinstance(tools, list) else []

    def _lasso(self):
        """The tool of the letter L now."""
        return next((tool for tool in self._used() if tool in LASSOS), LASSOS[1])

    def _letter_first(self):
        """After V, say, the letter L chooses the lasso from before the brush: it stands before that one again in PhotoCraft's
        list, which has noted the brush by now and does not do so again while it is in the hand."""
        lasso, tools = self.theirs.get("letter", BRUSH), self._used()
        if lasso != BRUSH and tools:
            rest = [tool for tool in tools if tool not in (lasso, BRUSH)]
            with contextlib.suppress(ControlError):
                self.client.run("prefs.set", values={GROUPS: [lasso, *rest, BRUSH]})

    def _letter_back(self):
        """Make the lasso from before the brush the tool of the letter L again: choose it for a moment. PhotoCraft notes
        a tool once a frame, so one look lies between it and the next."""
        lasso = self.theirs.pop("letter", BRUSH)
        if lasso != BRUSH:
            self._set(lasso)
            self._look()

    # the file --------------------------------------------------------------------------------------------------

    def _save(self, use):
        if self.path is None:
            return
        try:
            if self.theirs and use:
                self.path.write_text(json.dumps({**self.theirs, "use": use}), encoding="utf-8")
            else:
                self.path.unlink(missing_ok=True)
        except OSError:
            pass  # a crash then leaves PhotoCraft's tool as it is

    def _load(self):
        """What an earlier session left, read once. Whether there was something."""
        if self._read:
            return False
        self._read = True
        if self.use or self.theirs or self.path is None or not self.path.is_file():
            return False
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = None
        kept = kept if isinstance(kept, dict) else {}
        found = {name: kept[name] for name in ("tool", "letter") if isinstance(kept.get(name), str)}
        if "tool" in found and kept.get("use") in ("pick", *BRUSHES):
            self.theirs, self.use = found, kept["use"]
            return True
        self._save("")
        return False

    def _say(self, text, *args):
        if self.log is not None:
            self.log.info(text, *args)


def _offered(menus):
    """Whether each item of PhotoCraft's menus can be chosen now, by its id."""
    found, rest = {}, [menus]
    while rest:
        one = rest.pop()
        if isinstance(one, dict):
            if isinstance(one.get("id"), str):
                found[one["id"]] = one.get("enabled") is not False
            rest += one.values()
        elif isinstance(one, list):
            rest += one
    return found
