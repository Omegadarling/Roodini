# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Banana API (NEXUSAI SERVICES LLC's service, formerly nanobananaapi.ai; not Google): Generate from words only.

Banana API takes input pictures only as public links, so Roodini never sends it a picture, a selection or a
reference: only the prompt, an aspect ratio and, where the model takes them, a resolution and the output format. The
job runs in the background: the request returns a task id, and ``record-info`` is read every few seconds, more slowly
as it goes on, until the picture is ready, Cancel is pressed or the client's time-out ends the wait. The finished
picture is fetched from its link without the key, from an allowed host only (``cloud_http.RESULT_HOSTS``).
"""

from __future__ import annotations

import math
import re
from urllib.parse import quote

from PIL import Image, ImageOps

from . import cloud_http
from . import cloud_models as cm

BASE = "https://api.bananaapi.io/api/v1/nanobanana/"
DEFAULT = "generate-3"
MODELS = {"generate-3": "Nano Banana 3"}
# Endpoints whose bodies the docs leave out. A live check (2026-12-20) sent each Nano Banana 3's body: all three took
# it, drew the asked shape at 1K and charged 4 (2.1), 8 (2) and 18 (Pro) credits, against 4 for Nano Banana 3. They
# are in the catalog for the artist to add; Automatic still uses DEFAULT only.
UNCONFIRMED = {"generate-2-1": "Nano Banana 2.1", "generate-2": "Nano Banana 2", "generate-pro": "Nano Banana Pro"}
# Documented but never called live: Nano Banana 2 Lite (docs read 2026-12-20). Its schema has only prompt, imageUrls,
# aspectRatio and callBackUrl ("Outputs one 1K JPEG image per task"); the resolution, googleSearch and outputFormat of
# its example are not in the schema, so Roodini sends only the prompt and the ratio (``body``).
UNTRIED = {"generate-2-lite": "Nano Banana 2 Lite"}
LITE = "generate-2-lite"
OFFER_UNCONFIRMED = True  # also offers UNTRIED
# Menu order: the newest first; Nano Banana 2 last, replaced by 2.1 (same pictures' line at half the price) but kept
# for an artist who chose it.
ORDER = ("generate-3", "generate-2-1", "generate-2-lite", "generate-pro", "generate-2")
RATIOS = ("1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9")
CREDIT_USD = 0.005  # one Banana API credit (Nano Banana 3 at 1K: 4 credits, at 2K: 6, live check 2026-12-20)
# What each resolution draws, measured: "1K" about 1 MP (1344 x 756 at 16:9, 895 x 1120 at 4:5), "2K" about 4 MP
# (3061 x 1312 at 21:9). 1K serves a canvas of up to 1.6 MP (Roodini enlarges it at most 1.27 times a side); larger
# canvases get 2K. 4K (about 16 MP) is never asked for: at the 2K picture's 2 bytes a pixel its PNG would pass
# cloud_http.MAX_FILE, and the paid result would be refused on download.
ONE_K = 1.6 * 1024 * 1024
POLL = (4, 4, 5, 6, 8, 10)  # seconds between reads of the task, then every 10 s
_TASK = re.compile(r"[A-Za-z0-9_-]{1,128}")
_NO_IMAGE = "No usable cloud image was returned."  # cloud_images._NO_IMAGE, which imports this module
_SAID = re.compile(r"[A-Za-z0-9 .,;:'!?()%/-]+")


def models():
    offered = {**MODELS, **(UNCONFIRMED if OFFER_UNCONFIRMED else {}), **(UNTRIED if OFFER_UNCONFIRMED else {})}
    return {endpoint: offered[endpoint] for endpoint in ORDER if endpoint in offered}


AUTOMATIC = {"generate": DEFAULT}


# At 1K as each model charged in the live check (2026-12-20), at 2K as bananaapi.io/pricing lists them (research of
# 2026-12-20); one credit is CREDIT_USD. Nano Banana 2 Lite: the pricing page's 4 credits.
PRICES = {"generate-3": "$0.02 (4 credits) at 1K, $0.03 (6) at 2K",
          "generate-2-1": "$0.02 (4 credits) at 1K, $0.03 (6) at 2K",
          "generate-2": "$0.04 (8 credits) at 1K, $0.06 (12) at 2K",
          "generate-pro": "$0.09 (18 credits) at 1K and at 2K",
          LITE: "$0.02 (4 credits), 1K only"}
# What was not checked live (2026-12-20): Nano Banana 3 drew 1K and 2K at 16:9, 21:9 and 4:5; the others 1K 1:1 once.
CHECKED = {"generate-3": "",
           "generate-2-1": "Only 1K at 1:1 was checked live; 2K and the other shapes are from the docs.",
           "generate-2": "Only 1K at 1:1 was checked live; 2K and the other shapes are from the docs.",
           "generate-pro": "Only 1K at 1:1 was checked live; 2K and the other shapes are from the docs.",
           LITE: "Not called live yet: its words-and-shape request and its 1K JPEG result are from the docs."}
_SIZES = cm.SizeRule("ratios", ratios=RATIOS, tiers=(("1K", ONE_K), ("2K", math.inf)))
_ONE_K_ONLY = cm.SizeRule("ratios", ratios=RATIOS, tiers=(("1K", math.inf),))  # Nano Banana 2 Lite: one 1K picture
# The best-of list (cloud_menu): Nano Banana 3 only. No other Banana API model is much cheaper (2.1 and 2 Lite cost
# the same 4 credits at 1K), so there is no fast/cheap second.
DEFAULT_ON = {"generate-3": ("generate",)}


def catalog():
    """Words only: Banana API takes input pictures only as public links, so it is never sent one."""
    return [cm.CloudModel("bananaapi", endpoint, name, ("generate",), size=_ONE_K_ONLY if endpoint == LITE else _SIZES,
                          sends_pictures=False, price=PRICES.get(endpoint, ""), default_on=DEFAULT_ON.get(endpoint, ()),
                          unconfirmed=CHECKED.get(endpoint, "Not checked live yet."))
            for endpoint, name in models().items()]


def request(client, key, job):
    """The cloud_models hook: the words only."""
    return generate(client, key, job.prompt, job.size, job.model.model)


def ratio(size):
    """The listed aspect ratio nearest the requested canvas."""
    want = size[0] / size[1]
    return min(RATIOS, key=lambda r: abs(math.log(want * int(r.split(":")[1]) / int(r.split(":")[0]))))


def resolution(size):
    return "1K" if size[0] * size[1] <= ONE_K else "2K"


def body(endpoint, prompt, size):
    """The submit body. Nano Banana 2 Lite's schema has no resolution or output format (always one 1K JPEG): it gets
    only the words and the ratio. Every other model takes Nano Banana 3's body (live check, 2026-12-20)."""
    if endpoint == LITE:
        return {"prompt": prompt, "aspectRatio": ratio(size)}
    return {"prompt": prompt, "resolution": resolution(size), "aspectRatio": ratio(size), "outputFormat": "png"}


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


def wait(client, key, headers, data):
    """The finished picture of a task, from the submit reply's ``data`` (its ``taskId``): ``record-info`` is read every
    few seconds (``POLL``) until ``successFlag`` is 1, then the picture is fetched without the key from an allowed host.
    Flags 2 and 3 are failures. The client's deadline and Cancel end the wait."""
    task_id = data.get("taskId")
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
        return client.image(_link(data), hosts=cloud_http.RESULT_HOSTS["bananaapi"])
    raise cloud_http.CloudError("Cloud request timed out.")


def generate(client, key, prompt, size, model=None):
    endpoint = model or DEFAULT
    if endpoint not in models():
        raise ValueError("This model does not support the requested operation.")
    headers = {"Authorization": "Bearer " + key}
    data = body(endpoint, prompt, size)
    shape = data["aspectRatio"]
    result = wait(client, key, headers, _answer(client.json(BASE + endpoint, headers=headers, data=data), key))
    a, b = map(int, shape.split(":"))
    if abs(math.log(size[0] * b / (size[1] * a))) > 0.005:
        client.notes.append(f"Banana API draws set shapes, so it drew {shape}; "
                            f"Roodini fitted the result to {size[0]} × {size[1]}.")
    if endpoint == LITE and size[0] * size[1] > ONE_K:
        client.notes.append(f"Nano Banana 2 Lite draws about one megapixel only; Roodini enlarged the result to "
                            f"{size[0]} × {size[1]}.")
    return ImageOps.fit(result, size, Image.Resampling.LANCZOS)
