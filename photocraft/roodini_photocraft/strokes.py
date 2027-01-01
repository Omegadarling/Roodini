# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""A ring that has filled itself. PhotoCraft's Selection Brush marks the inside too whenever a stroke ends near where it
began: somebody went once round the rim of a plate, to wipe off a dark line, and the meal on it was marked as well.

PhotoCraft does not tell of it. But Roodini knows the way of the pointer (win_shortcut.Hand.ways) and how wide the brush
is, so it knows what the strokes can have painted, and a moment later how much of the picture is selected
(measure.Measure). Where that is much more, the bar says so and offers to keep the painted ring alone (next_step).

Windows only, as the way of the pointer is. Nothing is asked of PhotoCraft here until that button is pressed."""

from __future__ import annotations

import threading
from typing import Any, NamedTuple

from PIL import Image, ImageDraw

from . import later
from .bridge import PCImage, layer_ids
from .canvas_actions import MOVED
from .canvas_pick import photocraft_on_screen, to_picture
from .control import ControlError
from .lent_tool import BRUSH
from .selection_advice import area_label, tab_file

STEP = "Selection Brush"  # what PhotoCraft's History calls a stroke
LOADED = "Load Selection"  # and a pick of Roodini's Select
TIMES, LEAST = 1.6, 0.005  # so many times what was painted, and so much of the picture more, is not the brush alone
DRAWN = 700  # the longer side of the little picture in which the strokes are added up
MANY = 12  # strokes since the last figure: with more nothing is said
NOT_DONE = "That did not work. Take the inside away with the eraser instead."
PIECES = 64  # a stroke is cut into so many at the most until none closes any more


class Stroke(NamedTuple):
    points: tuple[tuple[float, float], ...]  # in the picture's pixels
    size: float


class Ring(NamedTuple):
    key: str  # the document key it is true of
    strokes: tuple[Stroke, ...]  # the last steps of the History, each one of them


class Strokes:
    """``Workspace.strokes``. Tk's thread only, but for ``_repaint``."""

    def __init__(self, ws: Any) -> None:
        self.ws = ws
        self.ring: Ring | None = None
        self._base: tuple | None = None  # (picture, share, History) where the share was known last
        self._since: list[Stroke] = []  # painted after that
        self._last: Any = None  # the newest way that was looked at
        self._view: Any = None  # how the picture lay at the last look with no button down
        self._working = False
        self._rubbed: list[Stroke] = []  # what the eraser has taken out of this selection (``left_out``)

    def look(self, pc: dict) -> None:
        """At every ``sync``."""
        hand = self.ws.bar.tether.hand()
        ways = getattr(hand, "ways", None)
        if not isinstance(ways, tuple):
            return
        if self.ws.bar.tether.down(1, 2) is True:  # Windows' codes of the mouse buttons
            return
        fresh = ways[next((i + 1 for i, way in enumerate(ways) if way is self._last), 0):] if ways else ()
        if fresh and not self.ws.bar.watcher.looks_since(fresh[-1].ended):
            return  # what it has done shows with the next look at PhotoCraft
        self._last = ways[-1] if ways else None
        doc, view = pc.get("document") or {}, lies(pc)
        still, self._view = view is not None and view == self._view, view
        picture = doc.get("index"), doc.get("name"), doc.get("width"), doc.get("height")
        history, key = tuple(pc.get("history") or ()), pc.get("documentKey") or ""
        if self.ring is not None and self.ring.key != key:
            self.ring = None
        if not doc or not pc.get("selection"):
            self._base, self._since = (picture, 0.0, history) if doc else None, []
            self._rub(picture, [], new=True)
            return
        gone = [stroke for way in fresh if (stroke := self._stroke(way, pc, still, "subtract")) is not None]
        self._rub(picture, gone, new=bool(self._base and (self._base[0] != picture or LOADED in history[len(self._base[2]):])))
        painted = [stroke for way in fresh if (stroke := self._stroke(way, pc, still)) is not None]
        self._since += painted
        share = _share(area_label(self.ws.bar.service.bridge, pc))
        if share is None:
            return
        base, since, self._since = self._base, self._since, []
        self._base = picture, share, history
        if base is None or base[0] != picture or not since or len(since) > MANY:
            return
        added = history[len(base[2]):] if history[:len(base[2])] == base[2] else ()
        if added != (STEP,) * len(since):
            return  # something else was done in between, or a stroke that nobody saw
        could = covered(since, (doc["width"], doc["height"]))
        if share - base[1] > max(TIMES * could, could + LEAST):
            self.ring = Ring(key, tuple(since))
            self.ws.bar.call_soon(self.ws.sync)

    def _rub(self, picture, strokes, new: bool) -> None:
        """A removal leaves alone what was rubbed out (``Service._leave_beside``). ``new``: another selection has begun."""
        if new or strokes:
            self._rubbed = [*([] if new else self._rubbed), *strokes]
            self.ws.bar.service.bridge.rubbed = picture[1:], tuple(self._rubbed)

    def _stroke(self, way, pc, still, use: str = "") -> Stroke | None:
        """What the brush has painted with it, None where it was no stroke of the brush that marks, or nobody can tell. ``use``
        "subtract": what the eraser has taken out."""
        lent = getattr(self.ws.bar.service, "lent", None)
        window, size = photocraft_on_screen(self.ws.bar), pc.get("brush")
        if not still or window is None or not size or pc.get("tool") != BRUSH or (getattr(lent, "use", "") == "subtract") is not (use == "subtract"):
            return None
        doc = pc["document"]
        whole = doc["width"], doc["height"]
        found = [to_picture(pc["view"], window, whole, point) for point in way.points]
        if None in found:
            return None
        return Stroke(tuple((x * whole[0], y * whole[1]) for x, y in found), float(size))

    # Only the ring ----------------------------------------------------------------------------------------------------

    def keep_ring(self) -> None:
        """The button. The strokes are taken back and painted again in pieces, none of which closes: one step in the History,
        as the stroke was."""
        ring, ws = self.ring, self.ws
        if ring is None or self._working:
            return
        doc, service = ws.bar.watcher.snapshot().get("document") or {}, ws.bar.service
        self._working, self.ring, gone_on = True, None, later.in_photocraft(ws.bar.tether)

        def work():
            error = ""
            try:
                self._repaint(ring, doc, gone_on)
            except later.GoneOn:
                pass  # they paint on: the ring is no question any more
            except ValueError as err:  # in words of its own
                error = str(err)
            except Exception as err:  # noqa: BLE001 - the picture itself is not touched by any of it
                error = NOT_DONE
                service.app.log.warning("the ring was not painted again: %s", err)
            ws.bar.call_soon(done, error)

        def done(error):
            self._working = False
            ws.bar.watcher.look_soon()
            if error:
                ws.notice(error)
            ws.sync()

        threading.Thread(target=work, name="Roodini ring", daemon=True).start()

    def _repaint(self, ring: Ring, doc: dict, gone_on: Any = None) -> None:
        service = self.ws.bar.service
        client, bridge = service.client, service.bridge
        if not later.take(service._operation_lock, gone_on=gone_on):
            raise ValueError("Roodini is using the canvas. Try again in a moment.")
        try:
            ui = client.call("ui.inspect")
            now, index = ui.get("document") or {}, (ui.get("session") or {}).get("active")
            history, many = list(now.get("history") or ()), len(ring.strokes)
            if ((index, now.get("name"), tab_file(ui)) != (doc.get("index"), doc.get("name"), doc.get("path") or "")
                    or history[-many:] != [STEP] * many):
                raise ValueError(MOVED)
            image = PCImage(bridge, now["name"], index, path=tab_file(ui) or None, anchors=layer_ids(now.get("layers")))
            bridge.gone_to(image)  # from now on

            def run(command, **params):
                return bridge.run_in(image, command, **params)  # never in a photo they have gone to meanwhile

            for _stroke in ring.strokes:
                run("history.undo")
            painted = False
            try:
                for stroke in ring.strokes:
                    for piece in _open(stroke.points):
                        self._paint(run, piece, stroke.size)
                        painted = True
            except ControlError:
                if not painted:  # an older PhotoCraft cannot paint by itself: what was marked comes back
                    for _stroke in ring.strokes:
                        run("history.redo")
                raise
            first, made = len(history) - many, bridge.history(image)
            if len(made) - first > 1 and made[:first] == history[:first]:
                bridge.collapse(image, first, STEP)
            bridge.put_back(bridge.gone_to(image))
        finally:
            service._operation_lock.release()

    def _paint(self, run, points, size, pieces=PIECES) -> None:
        told = run("select.brush", points=[list(point) for point in points], size=size, mode="add")
        if isinstance(told, dict) and told.get("filled") and len(points) > 3 and pieces > 1:  # it closed all the same
            run("history.undo")
            middle = len(points) // 2
            self._paint(run, points[:middle + 1], size, pieces // 2)
            self._paint(run, points[middle:], size, pieces // 2)


def _open(points) -> list:
    """A stroke in three pieces that hang together: a ring in thirds has its ends far apart."""
    third = max(1, len(points) // 3)
    if len(points) < 6:
        return [points]
    return [points[:third + 1], points[third:2 * third + 1], points[2 * third:]]


def covered(strokes, size) -> float:
    """How much of a picture of this ``size`` the strokes can have painted, as a share of it."""
    sheet = drawn(strokes, size)
    return sheet.convert("L").histogram()[255] / (sheet.width * sheet.height)


def drawn(strokes, size, longest: int = DRAWN) -> Image.Image:
    """The strokes on a black sheet, ``size`` or smaller: no side is longer than ``longest``."""
    scale = min(1.0, longest / max(size))
    sheet = Image.new("1", tuple(max(1, round(side * scale)) for side in size))
    pen = ImageDraw.Draw(sheet)
    for stroke in strokes:
        places, half = [(x * scale, y * scale) for x, y in stroke.points], stroke.size * scale / 2
        if len(places) > 1:
            pen.line(places, 1, max(1, round(2 * half)))
        for x, y in places:
            pen.ellipse((x - half, y - half, x + half, y + half), 1)
    return sheet


def _share(label: str) -> float | None:
    """The figure of selection_advice.share_label again."""
    try:
        return float(label.strip("<>%")) / 100
    except (AttributeError, ValueError):
        return None


def lies(pc: dict) -> tuple | None:
    """How the picture lies on the screen."""
    view = pc.get("view")
    return (view.get("zoom"), tuple(view.get("center") or ()), tuple(view.get("canvas") or ())) if isinstance(view, dict) else None
