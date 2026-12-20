# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Runware: Generate, Edit (FLUX.1 Fill), Remove (FLUX Erase) and Expand (FLUX.1 Fill outpainting).

One POST to ``https://api.runware.ai/v1`` carries a list of one task. Pictures go inline as data URIs and come back
as base64 (``outputType: base64Data``), so nothing is fetched from a link afterwards. A task still running when the
request returns is read again with ``getResponse`` (an unconfirmed shape, see ``_processing``). The caller,
``cloud_images.render``, has already checked the key, the task and that the picture and selection share one canvas.
"""

from __future__ import annotations

import math
import uuid

from PIL import Image, ImageOps

from . import cloud_http, cloud_images

URL = "https://api.runware.ai/v1"
GENERATE = "runware:101@1"  # FLUX.1 Dev: sides of 128 to 2048 pixels in steps of 64
FILL = "runware:102@1"  # FLUX.1 Fill Dev: Edit inside a mask and Expand
ERASE = "bfl:flux@erase"  # FLUX Erase: Remove, with no prompt and no size
# The docs differ on where FLUX.1 Fill takes its pictures: the model's schema nests seedImage and maskImage under
# "inputs" (True), the guides put them at the top of the task (False). The live check flips this one switch if
# Runware rejects "inputs".
NESTED_INPUTS = True
STRENGTH = 0.8  # Edit inside the mask, Runware's own default
# Expand: within the 0.85 to 0.95 the docs advise. Unconfirmed that Fill takes it with outpaint: None leaves it out.
OUTPAINT_STRENGTH = 0.9
DILATE = 10  # FLUX Erase widens the selection by this many pixels (0 to 25)
STEP, LOW, HIGH = 64, 128, 2048
MAX_INPUT = 20 * 1024 * 1024  # each input picture
POLL_SECONDS = 3
OVERLOAD_WAIT = 10  # the longest wait before the one repeat of a request Runware was too busy to take
_PENDING = ("processing", "pending", "queued", "running", "inProgress")
_NO_IMAGE = cloud_images._NO_IMAGE
_SAME_SHAPE = 0.06  # the most a returned picture's proportions may differ (log of the ratio)


def _side(n):
    return max(LOW, min(HIGH, round(n / STEP) * STEP))


def frame(size):
    """The size Runware draws at for Generate and Edit: about 1 to 1.5 MP, each side a multiple of 64."""
    w, h = cloud_images._working_size(size)
    return _side(w), _side(h)


def _uri(image):
    data = cloud_images._png(image)
    if len(data) > MAX_INPUT:
        raise ValueError("The picture is too large to send to Runware.")
    return "data:image/png;base64," + cloud_images._base64(image)


def _common(task):
    """Ask for the cost and a PNG inline. Every task Roodini sends ends with these."""
    return {**task, "includeCost": True, "outputType": "base64Data", "outputFormat": "PNG"}


def _error(reply):
    errors = reply.get("errors") if isinstance(reply, dict) else None
    if not isinstance(errors, list) or not errors:
        return None
    code, wait = cloud_http.error_code({"errors": errors})
    named = f" ({code})" if code else ""
    return cloud_http.CloudError(f"Provider returned an error{named}.", code=code, retry_after=wait)


def _item(reply, task_id):
    """The reply's entry for ``task_id``, None while it is still running, or the error Runware gave."""
    if not isinstance(reply, dict):
        raise ValueError(_NO_IMAGE)
    error = _error(reply)
    if error is not None:
        raise error
    data = reply.get("data")
    if data is None:
        return None
    if not isinstance(data, list):
        raise ValueError(_NO_IMAGE)
    item = next((d for d in data if isinstance(d, dict) and d.get("taskUUID") == task_id), None)
    if item is None or _processing(item):
        return None  # getResponse may answer before the task has an entry
    return item


def _processing(item):
    """Unconfirmed: a task Runware has not finished after about 120 s is said to come back with status
    "processing". Any such status, with no picture yet, is read again later."""
    return item.get("status") in _PENDING and not (item.get("imageBase64Data") or item.get("imageDataURI"))


def _submit(client, headers, task):
    """Send the task once; repeat it once, with a new id, only when Runware was too busy to take it (it charges only
    for finished pictures). Returns the reply and the task's id."""
    for attempt in (0, 1):
        task_id = str(uuid.uuid4())
        try:
            return client.json(URL, headers=headers, data=[{**task, "taskUUID": task_id}]), task_id
        except cloud_http.CloudError as exc:
            wait = exc.retry_after if exc.retry_after is not None else 5
            if attempt or exc.code != "serviceOverloaded" or wait > OVERLOAD_WAIT:
                raise
            client.pause(wait)
    raise AssertionError("unreachable")


def run(client, key, task):
    """One task's picture, after polling for it while Runware works. Cancel and the client's time-out end the wait."""
    headers = {"Authorization": "Bearer " + key}
    reply, task_id = _submit(client, headers, _common(task))
    item = _item(reply, task_id)
    while item is None:
        client.pause(POLL_SECONDS)
        reply = client.json(URL, headers=headers, data=[{"taskType": "getResponse", "taskUUID": task_id}])
        item = _item(reply, task_id)
    cost = item.get("cost")
    if type(cost) in (int, float) and math.isfinite(cost) and 0 <= cost < 1000:
        client.cost = (float(cost), None)
    value = item.get("imageBase64Data") or item.get("imageDataURI")
    if not isinstance(value, str) or not value or value.startswith(("http:", "https:")):
        raise ValueError(_NO_IMAGE)  # never fetch a link: Roodini asked for the picture inline
    return client.image(value)


def _fit(result, work):
    if result.size != work:
        if abs(math.log(result.width * work[1] / (result.height * work[0]))) > _SAME_SHAPE:
            raise ValueError("The cloud result changed the image proportions.")
        result = result.resize(work, Image.Resampling.LANCZOS)
    return result


def _sized(client, work, size, verb):
    if abs(math.log(work[0] * size[1] / (work[1] * size[0]))) > 0.005:
        client.notes.append(f"Runware works in steps of 64 pixels, so it {verb} {work[0]} × {work[1]}; "
                            f"Roodini fitted the result to {size[0]} × {size[1]}.")


def _images(task, **pictures):
    if NESTED_INPUTS:
        task["inputs"] = pictures
    else:
        task.update(pictures)
    return task


def generate(client, key, prompt, size, model=None):
    work = frame(size)
    task = {"taskType": "imageInference", "model": model or GENERATE, "positivePrompt": prompt,
            "width": work[0], "height": work[1], "numberResults": 1}
    result = _fit(run(client, key, task), work)
    _sized(client, work, size, "drew")
    return ImageOps.fit(result, size, Image.Resampling.LANCZOS)


def edit(client, key, prompt, size, image, mask, model=None):
    work = frame(size)
    selection = mask.resize(work, Image.Resampling.BOX).point([0] + [255] * 255)
    if selection.getbbox() is None:
        raise ValueError("The selection is too small for this resolution.")
    # White marks what Runware may change, black what it keeps, as in Roodini's own selection.
    task = {"taskType": "imageInference", "model": model or FILL, "positivePrompt": prompt,
            "width": work[0], "height": work[1], "strength": STRENGTH}
    _images(task, seedImage=_uri(cloud_images._pixels(image, work)), maskImage=_uri(selection))
    result = _fit(run(client, key, task), work)
    _sized(client, work, size, "worked at")
    return result.resize(size, Image.Resampling.LANCZOS)


def remove(client, key, size, image, mask, model=None):
    work = cloud_images._working_size(size)
    selection = mask.resize(work, Image.Resampling.BOX).point([0] + [255] * 255)
    if selection.getbbox() is None:
        raise ValueError("The selection is too small for this resolution.")
    task = {"taskType": "imageInference", "model": model or ERASE,
            "inputs": {"image": _uri(cloud_images._pixels(image, work)), "mask": _uri(selection)},
            "settings": {"dilatePixels": DILATE}}
    result = _fit(run(client, key, task), work)
    return result.resize(size, Image.Resampling.LANCZOS)


def kept(mask):
    """The rectangle of the picture an Expand keeps: everything the selection leaves out."""
    protected = ImageOps.invert(mask)
    bounds = protected.getbbox()
    if not bounds or protected.crop(bounds).getextrema() != (255, 255) or bounds == (0, 0, *mask.size):
        raise ValueError("Runware expands a rectangular picture surrounded by empty canvas.")
    return bounds


def outpaint_plan(size, bounds):
    """Margins for Runware's outpaint, each a multiple of 64 and at least what was asked, and where in its result the
    requested canvas lies: (seed size, margins, result size, crop box)."""
    width, height = size
    left, top, right, bottom = bounds
    kw, kh = right - left, bottom - top
    asked = {"left": left, "top": top, "right": width - right, "bottom": height - bottom}
    scale = math.sqrt(max(1024**2, min(1536 * 1024, width * height)) / (width * height))
    for _ in range(64):
        sw, sh = max(STEP, round(kw * scale / STEP) * STEP), max(STEP, round(kh * scale / STEP) * STEP)
        sx, sy = sw / kw, sh / kh
        margins = {side: math.ceil(n * (sx if side in ("left", "right") else sy) / STEP) * STEP if n else 0
                   for side, n in asked.items()}
        total = sw + margins["left"] + margins["right"], sh + margins["top"] + margins["bottom"]
        if max(total) <= HIGH:
            break
        scale *= 0.92
    else:
        raise ValueError("The picture or margins are outside Runware's expansion limits.")
    if min(total) < LOW:
        raise ValueError("The picture or margins are outside Runware's expansion limits.")
    box = (margins["left"] - asked["left"] * sx, margins["top"] - asked["top"] * sy,
           margins["left"] + sw + asked["right"] * sx, margins["top"] + sh + asked["bottom"] * sy)
    return (sw, sh), margins, total, box


def outpaint(client, key, prompt, size, image, mask, model=None):
    bounds = kept(mask)
    seed, margins, total, box = outpaint_plan(size, bounds)
    task = {"taskType": "imageInference", "model": model or FILL, "positivePrompt": prompt,
            "width": total[0], "height": total[1],
            "outpaint": {"top": margins["top"], "right": margins["right"], "bottom": margins["bottom"],
                         "left": margins["left"]}}
    if OUTPAINT_STRENGTH is not None:
        task["strength"] = OUTPAINT_STRENGTH
    # No mask: Runware fills the margins around the picture it is given.
    _images(task, seedImage=_uri(cloud_images._pixels(image.crop(bounds), seed)))
    result = _fit(run(client, key, task), total)
    client.notes.append(f"Runware expands in steps of 64 pixels, so it drew {total[0]} × {total[1]}; "
                        f"Roodini cropped the result back to {size[0]} × {size[1]}.")
    return result.resize(size, Image.Resampling.LANCZOS, box=box)


def render(client, key, task, prompt, size, image, mask, model=None):
    if task == "generate":
        return generate(client, key, prompt, size, model)
    if task == "edit":
        return edit(client, key, prompt, size, image, mask, model)
    if task == "remove":
        return remove(client, key, size, image, mask, model)
    if task == "outpaint":
        return outpaint(client, key, prompt, size, image, mask, model)
    raise ValueError("Invalid cloud image request.")
