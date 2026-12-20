# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Banana API (NEXUSAI SERVICES LLC's service, formerly nanobananaapi.ai; not Google): Generate from words only.

Banana API takes input pictures only as public links, so Roodini never sends it a picture, a selection or a
reference: only the prompt, a resolution, an aspect ratio and the output format. The job runs in the background: the
request returns a task id, and ``record-info`` is read every few seconds, more slowly as it goes on, until the picture
is ready, Cancel is pressed or the client's time-out ends the wait. The finished picture is fetched from its link
without the key, from an allowed host only (``cloud_http.RESULT_HOSTS``).
"""

from __future__ import annotations

import math
import re
from urllib.parse import quote

from PIL import Image, ImageOps

from . import cloud_http

BASE = "https://api.bananaapi.io/api/v1/nanobanana/"
DEFAULT = "generate-3"
MODELS = {"generate-3": "Nano Banana 3"}
# Endpoints the docs list whose request bodies are not confirmed. They would get Nano Banana 3's body, so they stay
# out of the catalog unless this switch is turned on after a live check.
UNCONFIRMED = {"generate-2-1": "Nano Banana 2.1", "generate-2": "Nano Banana 2", "generate-pro": "Nano Banana Pro"}
OFFER_UNCONFIRMED = False
RATIOS = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")
CREDIT_USD = 0.005  # one Banana API credit
POLL = (4, 4, 5, 6, 8, 10)  # seconds between reads of the task, then every 10 s
_TASK = re.compile(r"[A-Za-z0-9_-]{1,128}")
_NO_IMAGE = "No usable cloud image was returned."  # cloud_images._NO_IMAGE, which imports this module
_SAID = re.compile(r"[A-Za-z0-9 .,;:'!?()%/-]+")


def models():
    return {**MODELS, **(UNCONFIRMED if OFFER_UNCONFIRMED else {})}


def ratio(size):
    """The listed aspect ratio nearest the requested canvas."""
    want = size[0] / size[1]
    return min(RATIOS, key=lambda r: abs(math.log(want * int(r.split(":")[1]) / int(r.split(":")[0]))))


def resolution(size):
    longest = max(size)
    return "1K" if longest <= 1700 else "2K" if longest <= 3400 else "4K"


def said(message, key):
    """A reply's own message, shown plainly only when it is short, plain text: no link, address or key."""
    if not isinstance(message, str):
        return ""
    text = " ".join(message.split())
    if (not text or len(text) > 160 or not _SAID.fullmatch(text) or "//" in text or "www." in text.lower()
            or (key and key in text)):
        return ""
    return text


def _answer(reply, key):
    """The reply's ``data`` when its ``code`` says success, or a CloudError naming the code (or its message)."""
    if not isinstance(reply, dict):
        raise ValueError(_NO_IMAGE)
    code = reply.get("code")
    if code == 200:
        data = reply.get("data")
        if not isinstance(data, dict):
            raise ValueError(_NO_IMAGE)
        return data
    if code in (400, 401, 404, 500):
        raise cloud_http.CloudError(f"Provider returned code {code}.")
    message = said(reply.get("msg") or reply.get("message"), key)
    raise cloud_http.CloudError(f"Provider said: {message}" if message else "Provider returned an error.")


def _failed(data, key):
    code, message = data.get("errorCode"), data.get("errorMessage")
    if code == 422 or (isinstance(message, str) and "sensitive" in message.lower()):
        return cloud_http.CloudError("Provider refused the prompt as sensitive.")
    text = said(message, key)
    return cloud_http.CloudError(f"Provider said: {text}" if text else "Provider could not make the picture.")


def _link(data):
    response = data.get("response")
    if not isinstance(response, dict):
        raise ValueError(_NO_IMAGE)
    link = response.get("resultImageUrl")
    if not link:
        links = response.get("resultImageUrls")
        link = links[0] if isinstance(links, list) and links else None
    if not isinstance(link, str) or not link.startswith("https://"):
        raise ValueError(_NO_IMAGE)
    return link


def generate(client, key, prompt, size, model=None):
    endpoint = model or DEFAULT
    if endpoint not in models():
        raise ValueError("This model does not support the requested operation.")
    headers = {"Authorization": "Bearer " + key}
    shape = ratio(size)
    body = {"prompt": prompt, "resolution": resolution(size), "aspectRatio": shape, "outputFormat": "png"}
    task_id = _answer(client.json(BASE + endpoint, headers=headers, data=body), key).get("taskId")
    if not isinstance(task_id, str) or not _TASK.fullmatch(task_id):
        raise ValueError(_NO_IMAGE)
    for attempt in range(10_000):  # the client's deadline and Cancel end this
        client.pause(POLL[min(attempt, len(POLL) - 1)])
        data = _answer(client.json(BASE + "record-info?taskId=" + quote(task_id, safe=""), headers=headers), key)
        if data.get("taskId") not in (None, task_id):
            raise ValueError(_NO_IMAGE)
        flag = data.get("successFlag")
        if flag == 0:
            continue
        if flag in (2, 3):
            raise _failed(data, key)
        if flag != 1:
            raise ValueError(_NO_IMAGE)
        credits = data.get("creditsConsumed")
        if type(credits) in (int, float) and math.isfinite(credits) and 0 <= credits < 100_000:
            client.cost = (credits * CREDIT_USD, credits)
        result = client.image(_link(data), hosts=cloud_http.RESULT_HOSTS["bananaapi"])
        break
    else:
        raise cloud_http.CloudError("Cloud request timed out.")
    a, b = map(int, shape.split(":"))
    if abs(math.log(size[0] * b / (size[1] * a))) > 0.005:
        client.notes.append(f"Banana API draws set shapes, so it drew {shape}; "
                            f"Roodini fitted the result to {size[0]} × {size[1]}.")
    return ImageOps.fit(result, size, Image.Resampling.LANCZOS)
