# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""Record every request each built-in cloud model sends, offline, to prove a change sends the same ones.

``record()`` runs every built-in model on each of its tasks (cloud_catalog.render) and Automatic's choice for each
provider and task (cloud_images.render) through a fake client that answers as each provider does, and returns what
went out: addresses, headers, bodies (pictures as hashes of their bytes) and form files. cloud_requests_050.json is
this record made from 0.50 (``python cloud_wire.py --record`` in a copy of it), on Windows. Another build of zlib packs
the same picture in other bytes, so cloud_pictures_050.json has what each picture in the record ``shows``.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
for _path in (HERE.parent.parent / "gimp-roodini", HERE.parent):  # the core beside photocraft/, then photocraft/
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from PIL import Image, ImageDraw  # noqa: E402

KEY = "offline-wire-key"
SIZE = (832, 416)
PROMPT = "A quiet harbour at dawn"
SKIP = ("instruct",)  # tasks 0.50 did not have
SENT = {}  # every picture that went out, by its hash


def _hash(data):
    name = "sha:" + hashlib.sha256(data).hexdigest()[:20]
    SENT[name] = data
    return name


def shows(data):
    """What does not depend on who packed the picture: how it is sent, its format, mode and size, what else is in the
    file, and a hash of its pixels."""
    way = "file"
    if not data.startswith(b"\x89PNG"):
        way, _, text = data.decode("ascii").rpartition(",")  # an address that holds the picture, or base64 alone
        way, data = way or "base64", base64.b64decode(text)
    with Image.open(io.BytesIO(data)) as image:
        pixels = hashlib.sha256(image.tobytes()).hexdigest()[:20]
        return " ".join([way, image.format, image.mode, f"{image.width}x{image.height}", *sorted(image.info), pixels])


def unpacked(cases, shown):
    """``cases`` with what each picture shows in the place of its hash."""
    return json.loads(re.sub(r"sha:[0-9a-f]{20}", lambda found: shown[found[0]], json.dumps(cases)))


def _png_b64(size=(64, 32)):
    buffer = io.BytesIO()
    Image.new("RGB", size, (40, 90, 160)).save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


REPLY = _png_b64()


def _scrub(value):
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(v) for v in value]
    if isinstance(value, str) and (value.startswith("data:image") or len(value) > 300):
        return _hash(value.encode("ascii", "replace"))
    return value


class Wire:
    """A fake cloud_http.Client: records each call, answers as the provider does, draws at the size asked for."""

    def __init__(self, size):
        self.size = size
        self.next = size
        self.calls = []
        self.notes = []
        self.cost = None
        self.ids = {}

    def _shape(self, data):
        if isinstance(data, dict):
            if isinstance(data.get("size"), str) and "x" in data["size"]:
                return tuple(int(n) for n in data["size"].split("x"))
            if isinstance(data.get("image_size"), dict):
                return data["image_size"]["width"], data["image_size"]["height"]
        if isinstance(data, list) and data and isinstance(data[0], dict) and "width" in data[0]:
            return data[0]["width"], data[0]["height"]
        return self.next

    def _reply(self, url, data):
        if "api.openai.com" in url or "openrouter.ai" in url:
            return {"data": [{"b64_json": REPLY}]}
        if "fal.run" in url:
            return {"images": [{"url": "data:image/png;base64," + REPLY}]}
        if "api.magnific.com" in url:
            return {"data": {"status": "COMPLETED", "task_id": "task-1",
                             "generated": ["https://ai-statics.magnific.com/result.png"]}}
        if "api.runware.ai" in url:
            task = data[0]["taskUUID"]
            return {"data": [{"taskUUID": task, "imageBase64Data": REPLY, "cost": 0.004}]}
        if "api.bananaapi.io" in url:
            if "record-info" in url:
                return {"code": 200, "data": {"taskId": "task-1", "successFlag": 1, "creditsConsumed": 4,
                                              "response": {"resultImageUrl": "https://tempfile.aiquickdraw.com/r.png"}}}
            return {"code": 200, "data": {"taskId": "task-1"}}
        raise AssertionError("unexpected address " + url)

    def json(self, url, *, headers=None, data=None):
        self.calls.append({"kind": "json", "url": url, "headers": dict(headers or {}), "body": _scrub(data)})
        if data is not None:
            self.next = self._shape(data)
        return self._reply(url, data)

    def multipart(self, url, *, headers=None, fields, files):
        items = files.items() if isinstance(files, dict) else files
        self.calls.append({"kind": "multipart", "url": url, "headers": dict(headers or {}),
                           "fields": {k: str(v) for k, v in fields.items()},
                           "files": [[name, filename, mime, _hash(blob)] for name, (filename, blob, mime) in items]})
        self.next = self._shape(fields)
        return {"data": [{"b64_json": REPLY}]}

    def image(self, value, *, hosts=()):
        self.calls.append({"kind": "image", "value": value if value.startswith("https://") else "inline",
                           "hosts": list(hosts)})
        return Image.new("RGBA", tuple(self.next), (40, 90, 160, 255))

    def pause(self, seconds):
        self.calls.append({"kind": "pause", "seconds": seconds})


def pictures(task, size=SIZE):
    """The canvas and selection a task is sent: none for Generate, an empty right-hand band for Expand."""
    if task == "generate":
        return None, None
    picture = Image.new("RGBA", size, (180, 170, 150, 255))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((200, 80, 420, 330), fill=(196, 24, 37, 255))
    draw.rectangle((0, 0, 60, 60), fill=(0, 0, 0, 0))
    mask = Image.new("L", size, 0)
    if task == "outpaint":
        picture.paste((255, 255, 255, 255), (640, 0, size[0], size[1]))
        mask.paste(255, (640, 0, size[0], size[1]))
    else:
        mask.paste(128, (180, 60, 440, 350))
        mask.paste(255, (196, 76, 424, 334))
    return picture, mask


def _outcome(call):
    wire = Wire(SIZE)
    count = iter(range(1, 10_000))
    with patch.object(uuid, "uuid4", side_effect=lambda: uuid.UUID(int=next(count))):
        try:
            result = call(wire)
            ended = list(result.size)
        except Exception as exc:  # noqa: BLE001 - the record says how a case ended, whatever it was
            ended = f"{type(exc).__name__}: {exc}"
    return {"calls": wire.calls, "notes": list(wire.notes), "cost": wire.cost, "result": ended}


def record():
    from roodini_photocraft import cloud_catalog, cloud_images

    cases = {}
    for row in cloud_catalog.builtin():
        for task in row["tasks"]:
            if task in SKIP:
                continue
            picture, mask = pictures(task)
            cases[f"{row['id']} {task}"] = _outcome(
                lambda wire, row=row, task=task, picture=picture, mask=mask:
                cloud_catalog.render(row, KEY, task, PROMPT, SIZE, picture, mask, wire))
    for provider, task in sorted(cloud_images.MODELS):
        if task in SKIP:
            continue
        picture, mask = pictures(task)
        cases[f"automatic {provider} {task}"] = _outcome(
            lambda wire, provider=provider, task=task, picture=picture, mask=mask:
            cloud_images.render(provider, KEY, task, PROMPT, SIZE, picture, mask, wire))
    return cases


if __name__ == "__main__":
    if "--record" in sys.argv:
        print("WIRE-BEGIN")
        print(json.dumps(record(), indent=1, sort_keys=True))
        print("WIRE-END")
