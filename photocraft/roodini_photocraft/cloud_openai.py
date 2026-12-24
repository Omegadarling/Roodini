# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""OpenAI GPT Image: Generate, Edit inside a selection, whole-picture instruction edits, Remove and Expand.

Words alone go to ``images/generations``. Anything with a picture goes to ``images/edits`` as a form: the canvas
first, then the artist's reference pictures, all as ``image[]``; a masked task adds ``mask``, transparent where the
model may paint (the first picture's). Generate with references sends only the references. The picture comes back
inline (``b64_json``). GPT Image may leave parts of an edit transparent, so a whole-picture edit asks for
an opaque background (inside a selection the original shows through instead). This is the example route of the
cloud_models contract for references and instruct.
"""

from __future__ import annotations

from PIL import Image, ImageOps

from . import cloud_models as cm

URL = "https://api.openai.com/v1/images/"
_VERSIONS = ("2.6 Flare", "2.6 Sunburst", "2.5 Flare", "2.5 Sunburst", "2")
# What Automatic sends for each task.
AUTOMATIC = {"generate": "gpt-image-2.5-flare", **{task: "gpt-image-2.5-sunburst" for task in cm.PICTURE_TASKS}}
# Up to 16 input pictures per edit: the canvas is one of them.
REFERENCES = {"generate": 16, "edit": 15, "instruct": 15}


def _slug(version):
    return "gpt-image-" + version.lower().replace(" ", "-")


def catalog():
    return [cm.CloudModel("openai", _slug(v), "GPT Image " + v, cm.TASKS, references=REFERENCES,
                          price="Billed by tokens") for v in _VERSIONS]


def request(client, key, job):
    work = job.model.size.frame(job.size)
    headers = {"Authorization": "Bearer " + key}
    body = {"prompt": job.prompt, "size": f"{work[0]}x{work[1]}", "quality": "medium", "output_format": "png",
            "model": job.model.model}
    if job.picture is None and not job.references:
        result = client.json(URL + "generations", headers=headers, data=body)
    else:
        if job.task == "instruct":
            body["background"] = "opaque"
        files = []
        if job.picture is not None:
            files.append(("image[]", ("canvas.png", cm.png(cm.pixels(job.picture, work)), "image/png")))
        for number, reference in enumerate(job.references, 1):
            files.append(("image[]", (f"reference-{number}.png", cm.png(reference), "image/png")))
        if job.task in cm.MASKED:
            # OpenAI edits the transparent pixels of its mask: where Roodini's (white) selection is.
            protect = Image.new("RGBA", work, "white")
            protect.putalpha(ImageOps.invert(job.mask(work)))
            files.append(("mask", ("mask.png", cm.png(protect), "image/png")))
        # One picture and no references: the form as 0.50 sent it, by name.
        form = dict(files) if len(files) == len({name for name, _ in files}) else files
        result = client.multipart(URL + "edits", headers=headers, fields=body, files=form)
    return cm.aligned(client.image(cm.first(result, "data", "b64_json")), job.size)
