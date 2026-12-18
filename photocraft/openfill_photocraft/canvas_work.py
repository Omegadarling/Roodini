# OpenFill for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Internal requests from the native Canvas bar. Never accept these flags from JSON."""

from dataclasses import dataclass


@dataclass
class CanvasRequest:
    new_image: bool = False
    margins: tuple[int, int, int, int] | None = None
    document: str = ""


def get_request(params):
    item = params.get("_canvas_request")
    return item if isinstance(item, CanvasRequest) else None


def render(service, image, app, params, seed, variations, model, request, *, frame=None, first=0):
    """Use the existing outpaint planner on a larger memory canvas before touching PhotoCraft. The Expand makes one
    result with each view where the model gives both (Service._outpaint's ``both``). ``frame``: + More after an
    Expand, the frame its first run drew (the picture with its empty new area, Service._expand_frame), drawn again with
    the views and seeds going on from the ``first`` results the batch has, never the grown canvas with them on it."""
    from PIL import Image

    from openfill import geometry

    from .bridge import PCImage

    class Draft(PCImage):
        def _inspect(self):
            return {"width": width, "height": height, "hasSelection": True}

    margins = request.margins
    if len(margins) != 4 or not any(margins) or any(
            type(v) is not int or (v != 0 and not 8 <= v <= geometry.EXPAND_LIMIT) for v in margins):
        raise ValueError("Check the expansion margins.")
    manual = model.startswith("cloud:")
    if frame is not None and (manual or tuple(margins) != frame["margins"]):
        raise ValueError("Check the expansion margins.")
    if not manual and not service._outpaint_model(app, model):
        raise RuntimeError("No enabled outpainting model is available. Check the Edit engine and models.")
    service._check_document()
    if frame is not None:
        full, chosen = frame["full"], frame["chosen"]
        width, height = full.size
    else:
        visible, _ = service.bridge._snapshot(image)
        lft, top, right, bottom = margins
        width, height = visible.width + lft + right, visible.height + top + bottom
        if geometry.fit_expand_margins(margins, visible.width, visible.height) != margins:
            raise ValueError("The requested canvas exceeds the expansion limit. Reduce the margins.")
    if manual:
        from . import cloud_jobs

        if not cloud_jobs._shape_ok((width, height)):
            raise ValueError("Cloud jobs support up to 20 MP and 8192 pixels per side.")
    draft = Draft(service.bridge, image.name, image.index)
    if frame is not None:
        draft.rgb_profile = frame.get("profile")
    else:
        draft.rgb_profile = image.rgb_profile
        full = Image.new("RGBA", (width, height))
        full.paste(visible, (lft, top))
        chosen = Image.new("L", full.size, 255)
        chosen.paste(0, (lft, top, lft + visible.width, top + visible.height))
    draft._snapshot = (service.bridge._revision(image), full, chosen)
    # The frame is the job's own: a layer click or a new selection in the picture never brings the real canvas back
    # over it (PCImage.pinned), and the canvas grows only once however often the commit is tried (commit_frame).
    draft.pinned, draft.framed = True, False
    service._check_document()
    if manual:
        layers = cloud_jobs.fill(service, app, draft, params, seed, variations, frame=(full, chosen))
    else:
        layers = service._outpaint(draft, app, params, seed, variations, model, both=True, first=first)
    if not layers or not draft.pending:
        raise RuntimeError("Could not plan an expansion for this frame. Try larger margins.")
    return draft


class FrameNotFinished(RuntimeError):
    """The canvas grew, but PhotoCraft did not take the expanded results (``commit_frame``); its cause says why."""


def commit_frame(bridge, image, draft, margins):
    """Only called beyond the normal revision, cancellation and commit checks. Safe to call again after a refusal: the
    canvas grows once (``draft.framed``), and the results stay pending until they are in."""
    from .bridge import PictureGone, PicturesAlike

    lft, top = margins[:2]
    if not getattr(draft, "framed", False):
        if image.pending:
            raise RuntimeError("Review the pending layers before expanding.")
        bridge.resize_canvas(image, draft.get_width(), draft.get_height(), lft, top)
        draft.framed = True
        image.layers.extend(draft.pending)
        image.pending, image.pending_group = draft.pending, draft.pending_group
    try:
        bridge.finish(image)
    except (PictureGone, PicturesAlike):
        raise
    except Exception as err:
        # The user may already have edited the new canvas. Never blindly undo their work.
        raise FrameNotFinished(
            "The canvas grew, but PhotoCraft could not finish adding the result. "
            "Check the layers and History before trying again. Undo the resize if needed."
        ) from err
