# SPDX-License-Identifier: Apache-2.0
"""Get per-object alpha mattes from ComfyUI's built-in WeVisOne-VL node."""

from __future__ import annotations

import atexit
import hashlib
import io
import ipaddress
import json
import math
import re
import socket
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageChops, ImageFilter, ImageStat

from roodini.backend import BackendUnavailable, GenerationCancelled
from roodini.comfy_api import ComfyApiError, ComfyClient, ComfyExecutionError, somebody_has
from roodini.sources import get_source

from . import brand, named_thing
from .local_removal import grow_support
from .pieces import pieces
from .selection_cache import Answers, Cut, fingerprint, png
from .selection_description import (
    at_position,
    bounded_subject,
    counted_masks,
    counted_position,
    ordered_selection,
    position,
    request_subject,
    surroundings,
)

DEFAULT_QUERY = "all distinct visible foreground objects"
# ComfyUI's input subfolder the pictures Select reads are sent to (OpenFill sent them to openfill/selection).
SELECTION_UPLOADS = f"{brand.UPLOAD_FOLDER}/selection"
# A click that none of those objects is under. Measured 2026-11-25 on 77 objects, each clicked at its innermost
# point: the model's list held the object for 51, and for 23 it held nothing at the click (a swan alone on a lake,
# a dog on a beach, a man in a doorway among them). The same question about a close-up around the click found 12
# of the 26 that had failed, and asking what is at the point found 9 more: 72 of 77.
CLOSE_UPS = (0.4, 0.7)  # the close-up's side, as a share of the picture's longer side; the wider one when the first cuts the object off
POINT_QUESTION = "What is the object at the point <point><{x}><{y}></point>? Answer with a short noun phrase."
# People are what the list leaves out most: of four tourists it holds four backpacks and seven shoes (2026-12-24). Asked
# for all people the model always finds some, also where there are none: a plant, nine knives, fifteen strips of a
# mountain lake. So it is asked first whether there are any. It answers with a point on each, or with "none", and only a
# matte that holds one of the points is a person. For the empty boat on that lake it named one point, and then listed
# fifteen people: where it lists more than twice as many as it counted it is guessing, and none of them counts. On the
# pictures with people (four tourists, a man in a cafe, a man on a beach) both numbers were the same.
PEOPLE_QUESTION = "Are there any people in this picture? Answer yes or no."
PEOPLE = "all people"
# What "the background" is behind. Measured 2026-12-30 on nine photos: asked for "the background" the model gave the wall
# without the table under a mug, with shreds of the window, half of a cat, or the sky above a castle without the grass
# before it. The main subject it named each time (dog, cat, mug, castle, bird, car, bakery, salmon, a man at his grill),
# and found it with a clean edge.
SUBJECT_QUESTION = "What is the main subject of this picture? Answer with a short noun phrase."
NO_SUBJECT = "It is not clear what stands in front in this picture."
FILLS = 0.97  # of the picture: more than that is no thing with a background
# What goes along with it into another place: the skateboard under the cat, the plate under the salmon, the umbrella in the hand. Asked so,
# the model says "The orange cat is sitting on a skateboard", and else "... on pavement", "... on a table": that is the place itself. So only
# these words count, and only where it gives a box for them (it says "on a chair" of many a portrait, too) and what is found there touches the
# thing. Measured 2026-12-31 on 100 photos and drawings: 14 times something was taken along, each time the right thing.
CARRIER_QUESTION = "Which object is {thing} sitting on, riding or holding? Answer with a short noun phrase, or none."
CARRIERS = ("skateboard|longboard|scooter|bicycle|bike|motorcycle|motorbike|moped|tricycle|unicycle|horse|pony|donkey|camel|elephant|sled|sledge|"
            "sleigh|snowboard|ski|surfboard|paddleboard|kayak|canoe|wheelchair|stroller|pram|buggy|swing|hammock|chair|armchair|stool|highchair|bench|"
            "throne|saddle|cushion|pillow|plate|dish|bowl|platter|tray|saucer|basket|crate|branch|twig|perch|stump|umbrella|parasol|guitar|violin|cello|"
            "trumpet|drum|ball|bat|racket|racquet|bag|handbag|backpack|suitcase|bouquet|balloon|kite|broom|sword|shield|staff|cane|spear")
_CARRIER = rf"((?:[\w'-]+ ){{0,3}}?({CARRIERS})(?:e?s)?)"
_CARRIES = re.compile(rf"\b(?:on|onto|in|inside|atop|astride|riding|holding|carrying|is|with) (?:a|an|the|his|her|its|their|some|two) {_CARRIER}\b(?! of)", re.IGNORECASE)
_ONLY_IT = re.compile(rf"(?:(?:a|an|the) )?{_CARRIER}", re.IGNORECASE)
LARGEST_CARRIER = 0.5  # of the picture
# "Blue jeans at lower right": where it is the light shows.
WHERE = re.compile(r"\s+(?:at|in|on|to|near)\s+(?:the\s+)?(?:far\s+)?(?:upper|lower|top|bottom|left|right|cent(?:er|re)|middle|"
                   r"foreground|background)\b.*", re.IGNORECASE)
A_PERSON = "part of a person"  # what hangs on a thing that somebody holds or stands on
NAME_SECONDS = 12.0  # for the name of what hangs on a thing, which is offered without it meanwhile
PEOPLE_WAIT = 10.0  # s for that question: behind other people's jobs the click goes on without it
EDGE = 3  # pixels of a close-up: a matte that runs on past its edge fades out a pixel or two before it
BOX_FIT = 0.5  # what was found fills less of a drawn box: it can be the bag of the person the box is round
# A thin part, such as a stick, fills little of any box round it. It is meant where it comes this near to every side, as
# a share of the box's longer one.
BOX_GAP = 0.15
# What was found fills this much of a drawn box or more, and does not stick out of it by more than this share of the
# longer side: the box is round that, if only loosely. Less is something small in there, such as the logo on a shirt, and
# what sticks out is more than was meant, such as the person in a coat: then the box may be round a part. Measured
# 2026-12-29 with 100 boxes a third or a half too wide on every side: 8 things fill less than this and 70 less than
# BOX_FIT, and there parts took the place of four right answers.
LOOSE, STICKS = 0.25, 0.05
# A box in which neither the things nor the parts of the picture lie, such as one round the vent of a gas mask or a piece of its
# hose: the model is asked what is in it, and that is looked for there, in the box and as much around it as BESIDE, enlarged to
# ENLARGED at least. Measured 2026-12-31 with 73 boxes round parts and small things in 20 photos, and 15 on an empty wall, floor or
# sky: 50 of the 73 found something before, 71 with this, and none of the 15. Of 82 boxes of 2026-12-29 whose truth is known 66 were
# right, and 71 with this; none got worse. The box alone, without anything around it, is one large object to the model.
IN_BOX_QUESTION = "What is the object in the box <box><{}><{}><{}><{}></box>? Answer with a short noun phrase."
BESIDE, ENLARGED = 0.4, 768
FILLS_BOX = 0.1  # what is found fills less of the box: the button on the pocket the box is round
PIECE = 0.25, 0.9  # something that runs through the box and fills so much of it is meant as far as the box goes; more is a wall
# A click on a small thing that lies on the picture's main subject: the list holds the subject, not the earring
# or the printed logo that was clicked. Measured 2026-11-25 (77 clicks): the
# list's matte under the click was 74% of the picture for the earring and 55% for the logo, 52% for a whole apple
# that was right; the next largest was a cat at 21%. Asked what is at the point, the model named the earring and
# the logo, 0.7% and 3.5% of the listed matte. Names that were only a piece of what was meant: a backpack 8% of a
# group of tourists, a charger 12% of a cable, shirts and coats 39 to 69% of a person.
SUBJECT = 0.3   # a listed matte this share of the picture or more is the main subject: ask what is at the click
SMALL = 1 / 16  # and take the named thing when it is at most this share of the subject, below the backpack's 8%
# A click this close to a matte, as a share of the matte's longer side, is on it: 3 pixels of the model's 1536-pixel
# frame, about one and a half pixels of the panel's preview. Simulated 2026-11-25 on the 9 thin objects among the 95
# stored mattes (the analyst's click_sim, through _distance): a click on one lands on its matte 96% of the time without
# this and 99.7% with it; one preview pixel off, 87% without and 98% with it.
# Only for a thin matte (see _thick): a click just outside a large object is on something else, maybe a leash or a
# cable the list left out, and the close-up looks for that (WeVisOne._under_click).
NEAR_CLICK = 3 / 1536
# A matte that holds a solid square this share of its longer side wide beside the click is a large object: 31 px of the
# 1536 px frame. Measured 2026-11-25 at frame size: the stored leash, cable, hose and lamp cord are 8 to 20 px wide at the
# hit level, soft edges included. A square as wide as the click's window (7 px) called them large, and one preview pixel
# off them 88% of clicks were found; with 31 px, 98% (99% with no such rule), while a click 2 px beside a 300 px dog or
# off its corner is still not on it.
THICK = 0.02
# Cleaning a matte (clean_matte). Measured 2026-11-25 on the 95 mattes as the model first returned them, at the
# model's frame size: 4 change materially, all four on record as bad selections (a cable's faint haze, 12 times its
# solid area over the laptop and the desk, goes; "the plate of cookies" gets its faint cookies; a watercolour
# sailboat and power lines lose haze 0.9 and 0.3 times their solid area). 84 stay practically as they are, and 7
# change a little: up to 4% of the solid area made solid (the faint space between a chair's rungs or a bicycle's
# spokes, away from the soft edges of their holes, see RIM) or up to 7% dropped as haze.
SURE = 128     # alpha at which the model is sure a pixel is the object; fainter pixels closed in by sure ones are the object too
FAINT = 64     # under a quarter strength and far from the sure part, a pixel is haze
HAZE = 0.012   # how far from the sure part haze is still the object's edge, as a share of the matte's longer side
WORK = 640     # holes in the sure part are looked for on a copy no larger than this
# Pixels of the matte (the model's frame) around a truly empty pixel that are the soft edge of a hole, not faint parts
# of the object. Measured 2026-11-25 on the stored first-returned mattes: of the faint pixels the firming raised to
# solid, 100% lay within 3 px of an empty pixel for the drone (the grass seen through its landing gear), one mug and
# the dachshund, 89-93% for the other mug, the woman in the hall mirror and the apples; of the cake's cookies, 4%.
# A softer edge goes on past that while it runs on up to the sure part (_hole_edges). Left at RIM alone, a ramp 6 px
# wide came back soft, then 3 px of solid, then faint again, and 13 of the stored mattes had such a band at a hole
# (a mug's handle, a dog on a beach, a napkin); following the ramp, 8, smaller (a chair, a bicycle, the dog). Followed
# through any faint pixel that rises from its neighbour, the faint cookies around a gap came back speckled with solid
# pixels, five times as many as before (3641 against 726 on the stored mattes); with the sure part's side too, 698.
RIM = 3
# A ramp rises, or falls, at least this much from one pixel to the next: the smallest step that is not the rounding
# of a flat area (whose neighbours differ by 0 or 1).
RISE = 2
# Seconds a courtesy question (a shadow, an attached part) waits for a server that missed its health check.
# Measured 2026-11-25: between two removals ComfyUI did not answer for about 25 s while it swapped models, and
# the three-second check gave the shadow up at once.
PATIENCE = 12.0
# Seconds a courtesy question waits for the engine's port to take a connection. A running engine, even one busy
# loading a model, takes it at once (the system queues it); one that is not running refuses it, which Windows
# reports only after about a second of retries. The same as the core's own probe (LOOPBACK_PROBE_TIMEOUT).
KNOCK = 0.5
# The same for an engine on another computer, and how many times it is knocked on. Over Wi-Fi or a VPN one connection
# request can be lost, and the system sends it again only after its own retransmission timeout (1 s at the earliest,
# RFC 6298), so a single half-second knock called such an engine not running. 1.5 s lets a refusal come back as one
# (about a second, see KNOCK), and a refusal is believed at once; silence is knocked on once more with a fresh request.
# At most 3 s for a computer that is off, well inside the courtesy's PATIENCE.
FAR_KNOCK = 1.5
FAR_KNOCKS = 2
LOOKING_DEEPER = "Looking at the parts…"
ONCE_MORE = "That took too long, so Roodini looks once more…"
LOADS = "Running node 1.", "Running node 2."  # what ComfyClient.wait_for says while the picture and the model are read (``workflow``)
# What a refused connection says: Windows (WSAECONNREFUSED, 10061), Linux and macOS (ECONNREFUSED). Nothing listens at
# the engine's address any more; a wait that ran out, or a connection cut halfway, says something else.
REFUSED = ("winerror 10061", "econnrefused", "actively refused", "connection refused")
# Seconds within which a failed health check through an SSH tunnel was a refusal, not a wait: a refused or closed
# connection fails it in at most a KNOCK, while a busy engine makes it run out its 3 s (ComfyClient.is_alive).
QUICK = 1.5
# Seconds a tunnel opened for the question waits for the engine to answer before it is closed again
# (comfy_connection.ensure_connection). ssh that cannot reach the computer gives up sooner, after its ConnectTimeout of 8 s.
TUNNEL_WAIT = 15.0
# How deep a click goes: the slider on Select's bar. At 0 it takes the whole thing, as it always did. Each step more takes
# the next smaller part under the pointer: of a person the head, then the face, then an eye. The last takes the smallest.
DEEPEST = 3
# What the model is asked for them. Asked for "every separate part" of the things, or five other ways, it mostly gives the
# whole thing back; given general words, it finds what fits each of them, whatever the picture shows: a stick can be an
# arm. Measured 2026-12-29 on 95 parts of 28 pictures (photos, cartoons, drawings, renders), each clicked at its middle:
# the list of things alone has 12 of them, the six general questions 6 to 17 of the first 60, these three lists 85, with
# the question about the place itself (PART_HERE) 89. The first one brings most. On 26 pictures not used for choosing the
# words: 52 of 58 parts, the list of things 18.
PART_LISTS = ("heads. faces. hair. eyes. noses. mouths. ears. necks. arms. hands. legs. feet. tails. wings",
              "wheels. handles. lids. doors. windows. lights. screens. buttons. poles. seats. backrests. frames",
              "hats. shirts. trousers. skirts. shoes. accessories. prints. labels. straps")
PART_HERE = "the part at <point><{x}><{y}></point>"
PART_LENGTH = 2048  # tokens of an answer: a crowded picture has more than a hundred parts
SMALLER = 0.8  # a part is a step of its own at this share of the one before it, or less: two lists draw one head twice
# What is no part. The words also bring what lies behind the things: the wall is a "door", the sky a "window".
BACKDROP = 3  # it runs into so many edges of the picture
VAGUE, TORN = 0.3, 0.4  # so little of it is sure; so little of it hangs together
CRUMB = 1 / 50000  # of the picture: a dot nobody can see
# A loose piece of a part under this share of its largest one is a speck, such as a hair of the fur beside it. Of the 207
# loose pieces of 1,315 parts 89 are smaller, and only 46 lie between this and a twentieth.
SPECK = 1 / 200
# Those between the two stay in the part, for they can be a strand of its hair. But the pointer does not find the part by
# them: a face once lit up wherever a few crumbs of it lay on a car's grille.
LOOSE_PIECE = 1 / 20
# What a click takes is what is under it. A loose piece of less than so much of the one under the pointer, and further from it than this
# share of the picture's longer side, is something else: a click on a hose also took a bit of the collar on the other side of the head.
# Of the loose pieces of 95 parts whose truth is known those that belong to the thing are larger or lie within 0.027 (2026-12-31).
# A whole thing is found with surer edges, and what lies apart from it is often its own: the tip of a cat's tail, seen below the
# skateboard it sits on, is a hundredth of the cat. So of a whole thing only what nobody would miss goes.
STRAY, STRAY_OF_ALL, APART = 0.06, 0.002, 0.03
# A part of which the model is so unsure is no step: it is a blot with ragged edges. With the slider on the smallest part a click on the
# round grille of a gas mask took half the mask, the beard and the collar. Where such a blot is the smallest there is, where there is no
# part at all, and where the smallest covers more of the picture than BROAD, the place is looked at closer, in two views of these shares of
# the picture's longer side, enlarged to ENLARGED: what is at the point, and where that is. It counts where it is smaller than the last sure
# step and at most one edge of the view cuts it off. Measured 2026-12-31 on 168 spots in 47 pictures, each on a part or a small thing whose
# place is known: nothing that was right got worse. With BROAD at 0.02 three did (the logo in place of the label, the hub of a wheel). It
# costs up to four questions of about a second each, and only where it is needed. The smaller model found the grille from nine points of
# nine this way, and never before.
UNSURE, CLOSER, BROAD = 0.5, (0.4, 0.12), 0.03
MODEL = re.compile(r"wevisone[_-]vl[_-]([24])b[_-](bf16|int8_convrot)\.safetensors", re.IGNORECASE)


class NothingFound(ValueError):
    """The picture holds nothing the model matched at the click, in the box or for the description: the
    engine worked, there was just no such object there. Kept apart from the engine's own errors, so a
    caller can try another way."""


class EngineNotRunning(BackendUnavailable, ValueError):
    """Nothing serves at the engine's address: nothing takes a connection there or, through an SSH tunnel,
    the connection is refused or closed at once. It is not running, and no wait brings it back.
    Also a ValueError, as the local selection engine's "not running" always was."""


class EngineBusy(BackendUnavailable):
    """The engine takes connections but did not answer for ``PATIENCE`` seconds: it is running, busy elsewhere."""


# The first ComfyUI release with the WeVisOne-VL Detect node (comfy_extras/nodes_wevisone.py, pull request 17632).
FIRST_VERSION = "0.45"
ENGINE, MODEL_FILE = "engine", "model"  # what a computer that cannot run Select lacks (SelectModelMissing.need)


def too_old(folder) -> bool:
    """Whether the ComfyUI in ``folder`` (where its main.py is) says that it is older than FIRST_VERSION, so no model
    makes it run Select. False where it does not say."""
    try:
        text = (Path(folder) / "comfyui_version.py").read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False
    said = re.search(r"__version__\W+(\d+)\.(\d+)", text)
    return bool(said) and (int(said[1]), int(said[2])) < tuple(map(int, FIRST_VERSION.split(".")))


class SelectModelMissing(ValueError):
    """This ComfyUI cannot run Select at all: no Detect node, no encoder or no way to return answers in words.
    Still a ValueError, as these always were, so every handler of one still catches it. ``need`` says what is
    missing: ENGINE (a ComfyUI older than FIRST_VERSION), MODEL_FILE (no WeVisOne-VL model), or "" (not said)."""

    def __init__(self, message="", need=""):
        super().__init__(message)
        self.need = need


def encoder(client):
    if "WeVisOneDetect" not in client.object_info("WeVisOneDetect"):
        raise SelectModelMissing(
            f"This ComfyUI is too old for Select: it needs version {FIRST_VERSION} or newer, which has the "
            "WeVisOne-VL Detect node.", ENGINE)
    choices = []
    for name in client.combo_options("CLIPLoader", "clip_name"):
        match = MODEL.fullmatch(name.replace("\\", "/").split("/")[-1])
        if match:
            choices.append((int(match[1]), match[2].lower() == "bf16", name))
    if not choices:
        raise SelectModelMissing(
            "Select's model is not installed: get it in Manage models, or put a Comfy-Org WeVisOne-VL encoder in "
            "ComfyUI/models/text_encoders.", MODEL_FILE)
    return max(choices)[2]  # pass the loader's exact path back, including its separators


def workflow(name, source, query, length=1024):
    return {
        "1": {"class_type": "LoadImage", "inputs": {"image": source}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": name, "type": "stable_diffusion"}},
        "3": {
            "class_type": "WeVisOneDetect",
            "inputs": {
                "clip": ["2", 0],
                "image": ["1", 0],
                "task": "segmentation",
                "query": query,
                "individual_masks": True,
                "max_length": length,
            },
        },
        "4": {"class_type": "MaskToImage", "inputs": {"mask": ["3", 0]}},
        "5": {"class_type": "PreviewImage", "inputs": {"images": ["4", 0]}},
    }


def question_workflow(name, source, task, query):
    """One question about a picture: the model's answer in words (node 6) and, for a description, its mattes (node 5)."""
    graph = workflow(name, source, query)
    graph["3"]["inputs"]["task"] = task
    graph["6"] = {"class_type": "PreviewAny", "inputs": {"source": ["3", 3]}}
    if task == "freeform":
        del graph["4"], graph["5"]
    return graph


def _preview_masks(client, outputs, size, cancel):
    """Fetch only this prompt's temporary masks, in their original order.

    Crowded scenes may have dozens of instances. Bound outstanding reads and
    image decodes, and run all cancellation checks on the calling thread.
    """
    def check():
        if cancel():
            raise GenerationCancelled("Selection cancelled.")

    def read(item):
        data = client.view(item["filename"], item.get("subfolder", ""), "temp")
        with Image.open(io.BytesIO(data)) as image:
            if image.size != size:
                raise ValueError("The selection mask does not match the image dimensions.")
            return image.convert("L")

    check()
    if any(item.get("type") != "temp" for item in outputs):
        raise ValueError("The selection engine returned an unexpected preview.")
    masks = []
    if len(outputs) < 3:
        for item in outputs:
            masks.append(read(item))
            check()
    else:
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="roodini-mask") as pool:
            for start in range(0, len(outputs), 3):
                masks.extend(pool.map(read, outputs[start:start + 3]))
                check()
    return masks


def questions(client, name, cancel=lambda: False, seconds=60.0, *, answers=None):
    """``ask(picture, question)`` and ``segment(picture, description)`` on one server, for ``cast.find``.

    A picture is uploaded once however many questions are asked about it. ``seconds`` bounds all of
    them together: this is a courtesy to a removal, which goes ahead without it rather than wait
    behind somebody else's render."""
    if "PreviewAny" not in client.object_info("PreviewAny"):
        raise SelectModelMissing("This ComfyUI cannot return the selection model's answers in words.", ENGINE)
    uploaded = {}
    until = time.monotonic() + seconds

    def run(picture, task, query):
        if cancel():
            raise GenerationCancelled("Selection cancelled.")
        pixels, data = fingerprint(picture)
        if answers is not None:
            key = (client.base_url, name, pixels, task, query)
            saved = answers.get(key)
            if saved is not None:
                return saved
        if pixels not in uploaded:
            data = data or png(picture)
            digest = hashlib.sha256(data).hexdigest()
            uploaded[pixels] = client.upload_image(f"{digest}.png", data, subfolder=SELECTION_UPLOADS)
        for attempt in (1, 2):
            if cancel():
                raise GenerationCancelled("Selection cancelled.")
            prompt_id = client.queue_prompt(question_workflow(name, uploaded[pixels], task, query))
            try:
                history = client.wait_for(prompt_id, 1, until, poll_interval=0.25, cancel=cancel, shared_queue=True)
                break
            except BaseException as err:
                if attempt == 1 and isinstance(err, ComfyExecutionError) and err.is_loader_exhausted:
                    client.clear_cache()  # the server can load pictures again; ask once more
                    continue
                with suppress(Exception):  # Report the original error even if the server has stopped.
                    client.cancel_prompt(prompt_id)  # ours alone, and only while it still waits
                raise
        outputs = history.get("outputs", {})
        mattes = _preview_masks(client, outputs.get("5", {}).get("images", []), picture.size, cancel)
        text = "".join(str(part) for part in outputs.get("6", {}).get("text", []))
        if answers is not None:
            # Segment consumes only the mattes. Text alongside an empty result is no success.
            answers.put(key, text if task == "freeform" else "", mattes)
        return text, mattes

    def ask(picture, question):
        return run(picture, "freeform", question)[0]

    def segment(picture, description):
        return run(picture, "segmentation", description)[1]

    return ask, segment


def named(answer: str) -> str:
    """The model's short name for what it was asked about: the phrase it grounds first, else its first clause."""
    found = re.search(r"<ref>(.*?)</ref>", answer, re.DOTALL)
    phrase = found.group(1) if found else re.split(r"[.\n<]", answer)[0]
    phrase = re.sub(r"<[^>]*>", " ", phrase)
    phrase = re.sub(r"^\s*(a|an|the)\s+", "", phrase, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", phrase).strip(" .,:;")[:80]


def the(label: str) -> str:
    """A name of the model's as a sentence has it. It names things with a capital: "Dog", but also "TV" and "T-shirt"."""
    return "the " + (label if label[1:] and label[:2].isupper() else label[:1].lower() + label[1:])


def carrier(answer: str) -> tuple[str, str]:
    """(what the ``answer`` to CARRIER_QUESTION names, "black mesh office chair", and the word that counts in it, "chair"), or two ""."""
    if not re.search(r"<box><\d", answer):
        return "", ""
    text = " ".join(re.sub(r"<box>.*|</?ref>", " ", answer, flags=re.DOTALL).replace("_", " ").split()).strip(" .")
    found = _ONLY_IT.fullmatch(text) or next(reversed(list(_CARRIES.finditer(text))), None)
    return (found[1], found[2].lower()) if found else ("", "")


def close_up(size, point, share=CLOSE_UPS[0]):
    """The square around a click, inside the picture, as a Pillow box."""
    width, height = size
    side = max(64, round(max(size) * share))
    left = min(max(0, round(point[0] * width - side / 2)), max(0, width - side))
    top = min(max(0, round(point[1] * height - side / 2)), max(0, height - side))
    return left, top, min(width, left + side), min(height, top + side)


def _larger_than(whole, thing) -> bool:
    """Whether ``whole`` is clearly more than ``thing``, each counted as a share of its own picture."""
    def share(mask):
        return sum(mask.histogram()[SURE:]) / (mask.width * mask.height)

    return share(whole) > 1.3 * share(thing)


def cut_off(matte, cut_edges):
    """At how many edges where the picture goes on (left, top, right, bottom) a matte from a close-up is cut off: 0 when
    the close-up shows all of that object."""
    box = _solid_box(matte)
    if box is None:
        return 0
    touches = (box[0] < EDGE, box[1] < EDGE, box[2] > matte.width - EDGE, box[3] > matte.height - EDGE)
    return sum(cut and touched for cut, touched in zip(cut_edges, touches, strict=True))


def _solid_box(matte):
    """The bounds of what is at least half as strong as the strongest part of a matte, or None."""
    threshold = max(8, round(matte.getextrema()[1] * 0.5))
    return matte.point([0] * threshold + [255] * (256 - threshold)).getbbox()


def _visible(mask, peak):
    """Even a low-alpha window or wire can be intentional. Reject a faint fleck only
    when its *entire* extent fits inside the click's small tolerance window."""
    if peak < 8:
        return False
    reach = round(NEAR_CLICK * max(mask.size))
    if peak >= FAINT or reach < 1:
        return True
    x1, y1, x2, y2 = mask.point([0] * 8 + [255] * 248).getbbox()
    return max(x2 - x1, y2 - y1) > 2 * reach + 1


def _stray_pixel(mask, xy, level, occupied):
    """A remote matte can win on a stray dot under the click. Look for a disconnected
    speck, allowing a one-pixel strand that continues in any direction. Keep tiny objects
    in their own right, and fragments at an image edge, where continuity is unknown."""
    reach = round(NEAR_CLICK * max(mask.size))
    x, y = xy
    radius = reach + 2
    if reach < 1 or occupied < 16:
        return False
    # Clip, never pad. A speck that touches a real edge may continue outside it.
    patch = mask.crop(
        (max(0, x - radius), max(0, y - radius), min(mask.width, x + radius + 1), min(mask.height, y + radius + 1))
    )
    core = patch.point([0] * level + [255] * (256 - level))
    left, top, right, bottom = core.getbbox()
    return (
        left > 0 and top > 0 and right < core.width and bottom < core.height and right - left <= 2 and bottom - top <= 2
    )


def choose(masks, point) -> int | None:
    """Which of ``masks`` (masks or ``Cut``) a click at ``point`` means, or None: the light under the pointer and the
    click ask this one function, so what lights up is what a click selects.

    The smallest object actually under the point. When none is exactly under it, the nearest thin one within
    ``NEAR_CLICK`` is: a wire one pixel wide is hard to hit. A large object beside the click is not: the click was on
    something else."""
    best, rank = None, None
    for number, mask in enumerate(masks):
        xy = tuple(min(n - 1, int(p * n)) for p, n in zip(point, mask.size, strict=True))
        pixel = mask.getpixel(xy)
        if pixel < 8:
            # Most instances are nowhere near the click. A small window is enough
            # to rule them out even before measuring the peak of the whole frame.
            reach = 0 if rank is not None and rank[0] == 0 else round(NEAR_CLICK * max(mask.size))
            x, y = xy
            if not reach or mask.crop((x - reach, y - reach, x + reach + 1, y + reach + 1)).getextrema()[1] < 8:
                continue
        peak = mask.getextrema()[1]
        if not _visible(mask, peak):
            continue
        level = max(8, round(peak * 0.25))
        away = 0
        if pixel < level:
            if rank is not None and rank[0] == 0:
                continue
            away = _distance(mask, xy, level)
            if away is None or (rank is not None and away > rank[0]):
                continue
        # Count millions of pixels only in the candidates still in contention.
        occupied = sum(mask.histogram()[max(8, round(peak * 0.5)) :])
        if (rank is None or (away, occupied) < rank) and not _stray_pixel(mask, xy, level, occupied):
            best, rank = number, (away, occupied)
    return best


def _size(mask):
    """How many pixels of ``mask`` light up (canvas_live.drawn): faint ones too, or a step could light up more than the one before."""
    return sum(mask.histogram()[max(8, round(mask.getextrema()[1] * 0.25)) :])


def steps(whole, parts, point, *, every=True) -> list:
    """What a click at ``point`` can mean, one step after the other: first the whole thing, by ``choose`` among the
    picture's objects (None where it has none there), then the parts under the point, each clearly smaller than the one
    before. A thin part counts a little beside it too, as a thin object does. The words for the parts also bring several at once,
    both hoses of a mask with its straps: of the smallest one the last step is the piece at the point, once ``every`` list is known."""
    number = choose(whole, point)
    found = [None if number is None else whole[number]]
    under = [(size, part) for size, part in _under(parts, point) if not unsure(part)]
    for size, part in sorted(under, key=lambda one: one[0], reverse=True):
        if found[-1] is None or size <= SMALLER * _size(found[-1]):
            found.append(part)
    if every and len(found) > 1:
        piece = _piece_at(found[-1], point)
        if piece is not None and _size(piece) <= SMALLER * _size(found[-1]):
            found.append(piece)
    return [None if one is None else without_strays(one, point, STRAY if n else STRAY_OF_ALL) for n, one in enumerate(found)]


def _under(parts, point):
    return [(_size(part), part) for part in parts if choose([part], point) is not None and not _on_crumb(part, point)]


def unsure(part) -> bool:
    """Whether the model is unsure of more than half of a part (UNSURE)."""
    counts = part.histogram()
    return sum(counts[40:200]) > UNSURE * sum(counts[40:])


def doubtful(found, parts, point) -> bool:
    """Whether there may be something smaller at ``point`` than the last of the steps ``found``, which a closer look would find
    (WeVisOne.part_at): that one is large still, or there is a smaller one and nobody knows where it ends."""
    last = found[-1]
    if last is not None and len(found) > 1 and _size(last) > BROAD * last.width * last.height:
        return True
    return any(unsure(part) and (last is None or size <= SMALLER * _size(last)) for size, part in _under(parts, point))


def without_strays(mask, point, most=STRAY_OF_ALL):
    """``mask`` (or a ``Cut``) without the crumbs under ``most`` of what is at ``point`` that lie away from it (APART); itself where
    there are none."""
    cut = mask if isinstance(mask, Cut) else Cut(mask)
    found = cut.without_strays(point, most)
    return mask if found is cut else found if cut is mask else found.image()


def loose_pieces(pixels):
    """(a map in which every pixel of a piece has its number from 1 on, how large each is), or None where ``pixels`` hang together."""
    found = pieces(pixels.point([0] * SURE + [255] * (256 - SURE)))
    if len(found) < 2:
        return None
    numbers = Image.new("L", pixels.size)
    for number, piece in enumerate(found, 1):
        numbers.paste(number, mask=piece)
    return numbers, [piece.histogram()[255] for piece in found]


def strays(numbers, sizes, here, longer, most):
    """Where the crumbs are that do not belong to the piece ``here`` of ``loose_pieces``, or None."""
    small = [number for number, size in enumerate(sizes, 1) if size < most * sizes[here - 1]]
    if not small:
        return None
    block = 4  # how near they are is looked at on a copy so much smaller
    kept = numbers.point([255 if 0 < n <= len(sizes) and n not in small else 0 for n in range(256)])
    near = _larger(grow_support(_smaller(kept, block).point(lambda value: 255 if value else 0), max(1, round(APART * longer / block))), block,
                   numbers.size)
    away = [n for n in small if not ImageChops.darker(near, numbers.point([255 if k == n else 0 for k in range(256)])).getbbox()]
    if not away:
        return None
    gone = grow_support(numbers.point([255 if n in away else 0 for n in range(256)]), 2 * RIM)
    rest = numbers.point([255 if n and n not in away else 0 for n in range(256)])
    return ImageChops.subtract(gone, grow_support(rest, RIM))


def _piece_at(part, point) -> Cut | None:
    """Of a ``part`` in several pieces the one at ``point``, None where there is but one, or the point is beside them."""
    cut = part if isinstance(part, Cut) else Cut(part)
    x, y = (min(n - 1, int(p * n)) for p, n in zip(point, cut.size, strict=True))
    return next((piece for piece in cut.pieces() if piece.getpixel((x, y)) >= 8), None)


def separate(pixels) -> list[Image.Image]:
    """The pieces of a part, the pixels in its box, each with its own soft edge; [] where it hangs together. Crumbs are none
    (LOOSE_PIECE)."""
    found = pieces(pixels.point([0] * SURE + [255] * (256 - SURE)))
    sizes = [piece.histogram()[255] for piece in found]
    found = [piece for piece, size in zip(found, sizes, strict=True) if size >= LOOSE_PIECE * sizes[0]]
    if len(found) < 2:
        return []
    return [ImageChops.darker(pixels, ImageChops.subtract(grow_support(piece, 2 * RIM), _others(found, piece))) for piece in found]


def _others(found, piece):
    """All the pieces but this one."""
    rest = Image.new("L", piece.size)
    for one in found:
        if one is not piece:
            rest = ImageChops.lighter(rest, one)
    return rest


def _on_crumb(part, point) -> bool:
    """Whether what of ``part`` lies at ``point`` is only a crumb, a loose piece under LOOSE_PIECE of its largest one."""
    cut = part if isinstance(part, Cut) else Cut(part)
    x, y = (min(n - 1, int(p * n)) for p, n in zip(point, cut.size, strict=True))
    main, left, top = cut.main()
    x, y = x - left, y - top
    return not (0 <= x < main.width and 0 <= y < main.height and main.getpixel((x, y)))


def main_pieces(pixels):
    """(the pieces of a part that are no crumbs, a little wider all round as a click beside a thin one counts too, by how
    much), from the pixels in its box."""
    level, wide = max(8, round(pixels.getextrema()[1] * 0.25)), 2 + round(NEAR_CLICK * 1536)
    core = Image.new("L", (pixels.width + 2 * wide, pixels.height + 2 * wide))
    core.paste(pixels.point([0] * level + [255] * (256 - level)), (wide, wide))
    found = [(piece.histogram()[255], piece) for piece in pieces(core)]
    least, main = LOOSE_PIECE * max((size for size, _piece in found), default=0), Image.new("L", core.size)
    for size, piece in found:
        if size >= least:
            main = ImageChops.lighter(main, piece)
    return grow_support(main, wide), wide


def at_depth(found, depth):
    """Which of these ``steps`` a click takes at ``depth``: 0 is the whole thing, DEEPEST the smallest part. Where there
    are not so many steps it is the last one; None where nothing is there."""
    return found[-1] if depth >= DEEPEST else found[min(max(0, depth), len(found) - 1)]


def is_part(matte) -> bool:
    """Whether what came for the words of PART_LISTS can be a part of something: no wall, no sky, no haze, no shreds."""
    counts, area = matte.histogram(), matte.width * matte.height
    solid = sum(counts[SURE:])
    if solid < max(4, CRUMB * area) or sum(counts[200:]) < VAGUE * sum(counts[40:]):
        return False
    core = matte.point([0] * SURE + [255] * (256 - SURE))
    left, top, right, bottom = core.getbbox()
    if (left <= 1) + (top <= 1) + (right >= matte.width - 1) + (bottom >= matte.height - 1) >= BACKDROP:
        return False
    return pieces(core, most=1)[0].histogram()[255] >= TORN * solid


def without_specks(matte):
    """A part without its specks (SPECK) and their soft edge. All else stays as it is."""
    core = matte.point([0] * SURE + [255] * (256 - SURE))
    found = [(piece.histogram()[255], piece) for piece in pieces(core)]
    least = SPECK * max((size for size, _piece in found), default=0)
    if all(size >= least for size, _piece in found):
        return matte
    kept = Image.new("L", matte.size)
    for size, piece in found:
        if size >= least:
            kept = ImageChops.lighter(kept, piece)
    specks = grow_support(ImageChops.subtract(core, kept), RIM)
    return ImageChops.darker(matte, ImageChops.invert(ImageChops.subtract(specks, grow_support(kept, RIM))))


def choose_matte(masks, point):
    """The matte a click at ``point`` means (``choose``), cleaned as a selection; a description (``point`` None)
    selects all matches."""
    if point is not None:
        found = choose(masks, point)
        if found is None:
            raise NothingFound("No object found at that point. Click inside it or describe what to select.")
        return clean_matte(without_strays(masks[found], point))
    best = None
    for mask in masks:
        if _visible(mask, mask.getextrema()[1]):
            best = mask if best is None else ImageChops.lighter(best, mask)
    if best is None:
        raise NothingFound("No matching object found. Try a more specific description.")
    return clean_matte(best)


def _distance(mask, xy, level):
    """How far from ``xy`` the nearest pixel of ``mask`` at ``level`` or more lies, in pixels, or None when
    none lies within ``NEAR_CLICK``, or when the matte is thick there (``_thick``)."""
    reach = round(NEAR_CLICK * max(mask.size))
    if reach < 1:
        return None
    x, y = xy
    left, top = max(0, x - reach), max(0, y - reach)
    window = mask.crop((left, top, min(mask.width, x + reach + 1), min(mask.height, y + reach + 1)))
    found = [
        math.hypot(left + index % window.width - x, top + index // window.width - y)
        for index, value in enumerate(window.tobytes())
        if value >= level
    ]
    away = min((away for away in found if away <= reach), default=None)
    if away is None or _thick(mask, xy, level, reach):
        return None
    return away


def _thick(mask, xy, level, reach):
    """Whether ``mask`` beside ``xy`` is a large object rather than a thin one: whether it holds a solid square
    ``THICK`` of its longer side wide (never narrower than the click's window) whose edge passes within ``reach``
    of ``xy``, so whose middle lies within ``reach`` + half the side of it. A wire, a leash or a cable narrower
    than that, soft edges included, holds no such square."""
    side = max(2 * reach + 1, 2 * round(THICK * max(mask.size) / 2) + 1)
    x, y = xy
    span = reach + side - 1
    tile = mask.crop(
        (max(0, x - span), max(0, y - span), min(mask.width, x + span + 1), min(mask.height, y + span + 1))
    )
    if min(tile.size) < side:
        return False
    # Each step takes the minimum over a square ending at each pixel. Doubling
    # its width takes two shifts instead of a new rank filter at every pixel.
    width = 1
    while width < side:
        step = min(width, side - width)
        tile = ImageChops.darker(tile, ImageChops.offset(tile, step, 0))
        tile = ImageChops.darker(tile, ImageChops.offset(tile, 0, step))
        width += step
    # Only squares wholly on the picture count. Discard wrapped pixels.
    return tile.crop((side - 1, side - 1, *tile.size)).getextrema()[1] >= level


def _colour_distance(rgb, colour):
    red, green, blue = ImageChops.difference(rgb, Image.new("RGB", rgb.size, colour)).split()
    return ImageChops.lighter(red, ImageChops.lighter(green, blue))


def _strap_gaps(rgb, selected, opening, holes, colour, difference, count):
    """Find a thin, tapering second opening between a known hole and the outer edge.

    Two overlapping handles can enclose a sliver of background that the model
    filled completely. Look for its colour both in the larger opening and on
    the outside. Leave straight seams, weak contrast and the silhouette alone.
    """
    # Allow light and shade along the gap, but keep the same relative RGB.
    red, green, blue = ImageChops.subtract(rgb, Image.new("RGB", rgb.size, colour), offset=128).split()
    high = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    low = ImageChops.darker(red, ImageChops.darker(green, blue))
    chroma = ImageChops.subtract(high, low)
    match = ImageChops.darker(chroma.point([255] * 21 + [0] * 235), difference.point([255] * 76 + [0] * 180))
    # A narrow strip should be well inside the selected area with material
    # on both sides. Never erode an antialiased edge or an existing cutout.
    for gap in pieces(ImageChops.darker(match, selected), block=1, most=8):
        area = gap.histogram()[255]
        if area < 12:
            break
        if area > 0.06 * count:
            continue
        # Require agreement with the actual opening as well as its hue.
        if sum(difference.histogram(gap)[:32]) < area / 4:
            continue
        strip = gap.crop(gap.getbbox())
        if strip.width > strip.height:
            strip = strip.transpose(Image.Transpose.TRANSPOSE)
        length = strip.height
        if not 10 <= length <= 96 or 2 * strip.width > length or 4 * area > length * length:
            continue
        n = length // 3
        ends = [strip.crop((0, y, strip.width, y + n)).histogram()[255] for y in (0, length - n)]
        if min(ends) * 1.2 > max(ends):
            continue
        rim = grow_support(gap, 3)
        if ImageChops.subtract(rim, selected).getbbox():
            continue
        rim = ImageChops.subtract(rim, grow_support(gap, 1))
        shade = tuple(ImageStat.Stat(rgb, gap).median)
        distance = _colour_distance(rgb, shade)
        if ImageStat.Stat(distance, rim).median[0] < 64:
            continue
        nearby = grow_support(gap, min(36, 2 * length))
        if not ImageChops.darker(nearby, opening).getbbox():
            continue
        # Match the outside also, excluding mixed pixels along the silhouette.
        exterior = ImageChops.invert(ImageChops.lighter(grow_support(selected, 2), holes))
        outside = ImageChops.darker(nearby, exterior)
        # A coincidental match around a corner is not enough evidence.
        if ImageChops.darker(match, outside).histogram()[255] < 0.5 * outside.histogram()[255]:
            continue
        same = distance.point([255] * 12 + [0] * 244)
        if ImageChops.darker(same, outside).histogram()[255] < 16:
            continue
        # Weaken the correction along mixed edges. Keep it inside the gap.
        coverage = ImageChops.darker(gap, gap.filter(ImageFilter.BoxBlur(1)))
        confidence = chroma.point(lambda v: max(0, min(255, (18 - v) * 24)))
        yield ImageChops.multiply(coverage, confidence)


def _clear_openings(frame, matte):
    """Remove a bridge across a visible opening after resolving an ordered group.

    A noisy, faint stripe can become solid when the model lists several objects
    together. Trust an existing hole only where a continuous patch of the same
    colour sits inside a contrasting, selected rim. Keep thin details that
    actually differ from the background. Never change the cached instance masks.
    """
    bounds = matte.getbbox()
    if not bounds or frame.size != matte.size:
        return matte
    solid = matte.crop(bounds).point([0] * 128 + [255] * 128)
    holes = _enclosed(solid)

    def area(mask):
        return mask.histogram()[255]

    if area(holes) < 256:
        return matte
    result = matte
    for opening in pieces(holes, block=1, most=8):
        count = area(opening)
        if count < 256:
            break  # pieces are returned largest first
        x, y, right, bottom = opening.getbbox()
        width, height = right - x, bottom - y
        if min(width, height) < 12 or max(width, height) > 300:
            continue
        pad = min(128, max(width, height))
        crop = (max(0, x - pad), max(0, y - pad), min(solid.width, right + pad), min(solid.height, bottom + pad))
        sample = opening.crop(crop)
        x0, y0 = bounds[:2]
        region = (x0 + crop[0], y0 + crop[1], x0 + crop[2], y0 + crop[3])
        rgb = frame.crop(region).convert("RGB")
        colour = tuple(ImageStat.Stat(rgb, sample).median)
        difference = _colour_distance(rgb, colour)
        similar = difference.point([255] * 32 + [0] * 224)
        if area(ImageChops.darker(similar, sample)) < 0.8 * count:
            continue
        selected = solid.crop(crop)
        for gap in _strap_gaps(rgb, selected, sample, holes.crop(crop), colour, difference, count):
            if result is matte:
                result = matte.copy()
            # Neighbouring openings may identify the same gap. Cap alpha once.
            result.paste(ImageChops.darker(result.crop(region), ImageChops.invert(gap)), region)
        surface = pieces(similar, touching=sample, block=1, most=1)[0]
        left, top, r, b = surface.getbbox()
        if min(left, top, surface.width - r, surface.height - b) < 5:
            continue
        if area(ImageChops.darker(surface, sample)) < 0.8 * count:
            continue
        # Only correct a substantial intrusion, not routine antialiasing.
        inside = ImageChops.invert(grow_support(ImageChops.invert(surface), 2))
        if area(ImageChops.darker(inside, selected)) < 24:
            continue
        if area(ImageChops.darker(surface, selected)) > 0.4 * area(surface):
            continue
        ring = ImageChops.subtract(grow_support(surface, 5), grow_support(surface, 2))
        if area(ImageChops.darker(ring, selected)) < 0.85 * area(ring):
            continue
        if ImageStat.Stat(difference, ring).median[0] < 64:
            continue
        if result is matte:
            result = matte.copy()
        result.paste(0, region, surface)
    return result


def clean_matte(mask):
    """The matte as a selection. Barely visible specks go, so they do not enlarge PhotoCraft's selection
    bounds, and an opaque core becomes fully editable; the soft edge stays.

    The model is sure of most of an object and unsure of some: "the plate of cookies" came back with the
    plate solid and the cookies faint, a cable with a faint haze over the desk around it. So faint pixels
    that the sure part closes in on every side become sure, and then faint pixels far from the sure part
    are dropped. In that order: the other way round the haze cut would drop the cookies too. Truly empty
    holes (between a chair's slats) stay empty, with their own soft edge (``_hole_edges``), and a matte with
    no sure part at all (glass) stays as it is."""
    mask = mask.point(lambda alpha: 0 if alpha < 6 else 255 if alpha >= 250 else alpha)
    box = mask.getbbox()
    if box is None:
        return mask
    # A small subject can occupy just a few percent of the model frame. Work
    # on its nonempty region plus a margin, keeping the full frame's scale and
    # the original reduction grid. The empty surround preserves open holes.
    longer = max(mask.size)
    block = max(1, math.ceil(longer / WORK))
    margin = max(block, RIM + 1, round(HAZE * longer) + 1)
    left, top = (max(0, (n - margin) // block * block) for n in box[:2])
    right, bottom = (min(limit, -(-(n + margin) // block) * block) for n, limit in zip(box[2:], mask.size, strict=True))
    if (right - left) * (bottom - top) < 0.8 * mask.width * mask.height:
        region = mask.crop((left, top, right, bottom))
        mask.paste(_clean_region(region, longer, block), (left, top))
        return mask
    return _clean_region(mask, longer, block)


def _clean_region(mask, longer, block):
    sure = mask.point(lambda alpha: 255 if alpha >= SURE else 0)
    if sure.getbbox() is None:
        return mask
    inside = _enclosed(_smaller(sure, block).point(lambda value: 255 if value >= 128 else 0))
    if inside.getbbox() is not None:
        inside = _larger(inside, block, mask.size)
        unsure = ImageChops.darker(ImageChops.darker(inside, ImageChops.invert(sure)), mask.point(lambda alpha: 255 if alpha else 0))
        # At the matte's own size: the soft edge of an empty hole is a few of its pixels wide, finer than the copy.
        unsure = ImageChops.darker(unsure, ImageChops.invert(_hole_edges(mask, unsure, longer)))
        mask, sure = ImageChops.lighter(mask, unsure), ImageChops.lighter(sure, unsure)
    near = grow_support(_smaller(sure, block).point(lambda value: 255 if value else 0), max(2, round(HAZE * longer / block)))
    keep = ImageChops.lighter(_larger(near, block, mask.size), mask.point(lambda alpha: 255 if alpha >= FAINT else 0))
    return ImageChops.darker(mask, keep)


def _hole_edges(mask, unsure, longer):
    """The soft edges of ``mask``'s truly empty pixels, where they meet ``unsure`` (white): the faint pixels within
    ``RIM`` of an empty pixel and, beyond that, a ramp that runs on from the hole up to the sure part, followed to
    its end or to ``HAZE`` of the matte's longer side. A ramp pixel rises from the hole and falls from the sure part
    along a path, by at least ``RISE`` at each step. Faint texture around a hole that never reaches the sure part
    (the cake's cookies around a gap between them) rises and falls at random: it is not an edge, and is made solid,
    rather than left faint here and there."""
    edges = Image.new("L", mask.size)
    box = unsure.getbbox()
    if box is None:
        return edges
    steps = max(0, round(HAZE * longer) - RIM)
    # Only around the unsure pixels: a path longer than the edge can grow does not reach them. One pixel more for the
    # neighbours a step compares with, so they are the matte's own pixels, not ones a filter repeats at the crop's edge.
    margin = RIM + steps + 1
    region = (max(0, box[0] - margin), max(0, box[1] - margin), min(mask.width, box[2] + margin), min(mask.height, box[3] + margin))
    part = mask.crop(region)
    faint = part.point(lambda alpha: 255 if 0 < alpha < SURE else 0)
    rim = grow_support(part.point(lambda alpha: 255 if alpha == 0 else 0), RIM)
    up = _follow(part, faint, rim, steps, rising=True)
    down = _follow(part, faint, part.point(lambda alpha: 255 if alpha >= SURE else 0), RIM + steps, rising=False)
    edges.paste(ImageChops.lighter(rim, ImageChops.darker(up, down)), region[:2])
    return edges


def _follow(matte, faint, start, steps, rising):
    """``start`` (white) grown up to ``steps`` pixels into ``faint`` pixels, each at least ``RISE`` brighter (with
    ``rising``) or darker than a pixel of it beside them: where the matte keeps rising, or falling, away from it."""
    grown = start
    for _ in range(steps):
        if rising:   # the darkest grown pixel beside each pixel; white where there is none, so nothing is brighter
            beside = _around(ImageChops.lighter(ImageChops.darker(matte, grown), ImageChops.invert(grown)), lowest=True)
            step = ImageChops.subtract(matte, beside)
        else:        # the brightest grown pixel beside each pixel; black where there is none
            beside = _around(ImageChops.darker(matte, grown), lowest=False)
            step = ImageChops.subtract(beside, matte)
        more = ImageChops.lighter(grown, ImageChops.darker(faint, step.point(lambda change: 255 if change >= RISE else 0)))
        if ImageChops.difference(more, grown).getbbox() is None:
            break
        grown = more
    return grown


def _around(image, lowest):
    """The darkest (``lowest``) or brightest pixel of each pixel's 3 x 3 square, as MinFilter(3) and MaxFilter(3)
    give, from shifted copies: about a quarter of the time (7 against 26 ms on a 2048-pixel matte)."""
    pick, outside = (ImageChops.darker, 255) if lowest else (ImageChops.lighter, 0)
    result = image
    for offset in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        if offset == (0, -1):
            image = result   # up and down from what left and right gave: the whole square
        moved = Image.new("L", image.size, outside)
        moved.paste(image, offset)
        result = pick(result, moved)
    return result


def _smaller(mask, block):
    """``mask`` ``block`` times smaller, each pixel the mean of its block (the edge padded with black)."""
    if block == 1:
        return mask
    padded = Image.new("L", (-(-mask.width // block) * block, -(-mask.height // block) * block))
    padded.paste(mask, (0, 0))
    return padded.reduce(block)


def _larger(mask, block, size):
    """A mask from ``_smaller`` back at ``size``."""
    if block == 1:
        return mask
    return mask.resize((mask.width * block, mask.height * block), Image.Resampling.NEAREST).crop((0, 0, *size))


def _enclosed(sure):
    """The black patches of ``sure`` (black and white) that its white closes in on every side, in white.
    Black joins black at a corner too, so a gap of one pixel lets a patch out. Followed row by row through
    the black stretches, so the time goes with the number of stretches, not with the picture's size."""
    width, height = sure.size
    data = sure.tobytes()
    stretches, leader, outside = [], [], []

    def first(index):
        while leader[index] != index:
            leader[index] = leader[leader[index]]
            index = leader[index]
        return index

    above = []
    for y in range(height):
        here, behind = [], 0
        for found in re.finditer(rb"\x00+", data[y * width:(y + 1) * width]):
            start, end = found.span()
            index = len(stretches)
            stretches.append((y, start, end))
            leader.append(index)
            outside.append(y in (0, height - 1) or start == 0 or end == width)
            here.append(index)
            while behind < len(above) and stretches[above[behind]][2] < start:
                behind += 1
            for other in above[behind:]:
                if stretches[other][1] > end:
                    break
                one, two = first(other), first(index)
                if one != two:
                    leader[max(one, two)] = min(one, two)
                    outside[min(one, two)] = outside[one] or outside[two]
        above = here
    drawn = bytearray(width * height)
    for index, (y, start, end) in enumerate(stretches):
        if not outside[first(index)]:
            drawn[y * width + start:y * width + end] = b"\xff" * (end - start)
    return Image.frombytes("L", (width, height), bytes(drawn))


def box_pixels(size, box):
    """Map normalized drag endpoints to a nonempty Pillow box (exclusive right/bottom)."""
    x1, x2 = sorted((box[0], box[2]))
    y1, y2 = sorted((box[1], box[3]))
    return math.floor(x1 * size[0]), math.floor(y1 * size[1]), math.ceil(x2 * size[0]), math.ceil(y2 * size[1])


def choose_box_matte(masks, rect, cut_edges=(False, False, False, False)):
    """Match a box around an object to its whole matte, including holes and soft edges."""
    left, top, right, bottom = rect
    box_area = (right - left) * (bottom - top)
    best = None
    best_score = 0
    for mask in masks:
        peak = mask.getextrema()[1]
        if not _visible(mask, peak):
            continue
        threshold = max(8, round(peak * 0.5))
        core = mask.point([0] * threshold + [255] * (256 - threshold))
        x1, y1, x2, y2 = core.getbbox()
        # A fleck in a large box is not a match. Allow long thin and hollow
        # objects even when their filled area is a tiny fraction of the box.
        fleck = max(3, 2 * round(NEAR_CLICK * max(mask.size)) + 1)
        if max(x2 - x1, y2 - y1) <= fleck and (x2 - x1) * 10 < right - left and (y2 - y1) * 10 < bottom - top:
            continue
        # A matte cut off by the temporary crop needs a second look on the full image.
        touches = (x1 == 0, y1 == 0, x2 == mask.width, y2 == mask.height)
        if any(cut and touched for cut, touched in zip(cut_edges, touches, strict=True)):
            continue
        area = core.histogram()[255]
        inside = core.crop(rect).histogram()[255]
        if inside < area * 0.5:
            continue
        # Favor a tightly enclosed instance over a larger subject behind it. Use the
        # silhouette's bounds for fit so thin wires and hollow handles are eligible.
        overlap = (min(right, x2) - max(left, x1)) * (min(bottom, y2) - max(top, y1))
        union = box_area + (x2 - x1) * (y2 - y1) - overlap
        score = (inside / area) * (overlap / union)
        if score > best_score:
            best, best_score = mask, score
    return clean_matte(best) if best is not None else None


def _box_fit(matte, box):
    """How well a matte fills a drawn box: the share the two rectangles have in common."""
    found, (left, top, right, bottom) = _solid_box(matte), box_pixels(matte.size, box)
    if found is None:
        return 0.0
    x1, y1, x2, y2 = found
    common = max(0, min(right, x2) - max(left, x1)) * max(0, min(bottom, y2) - max(top, y1))
    return common / ((right - left) * (bottom - top) + (x2 - x1) * (y2 - y1) - common)


def _held(matte, box):
    """Whether a drawn box is round this ``matte``, if only loosely (LOOSE)."""
    found = _solid_box(matte)
    return found is not None and _box_fit(matte, box) >= LOOSE and _sticks_out(found, box_pixels(matte.size, box)) <= STICKS


def _sticks_out(found, drawn):
    """How far what lies in the box ``found`` reaches out of the one that was ``drawn``, as a share of that one's longer side."""
    return max(drawn[0] - found[0], drawn[1] - found[1], found[2] - drawn[2], found[3] - drawn[3]) / max(drawn[2] - drawn[0], drawn[3] - drawn[1])


def _spans(matte, box):
    """Whether a matte reaches from one end of a drawn box to the other, both ways, but for BOX_GAP."""
    found, (left, top, right, bottom) = _solid_box(matte), box_pixels(matte.size, box)
    if found is None:
        return False
    gap = BOX_GAP * max(right - left, bottom - top)
    return all(abs(one - other) <= gap for one, other in zip(found, (left, top, right, bottom), strict=True))


def in_box(masks, rect, cut_edges):
    """What a box ``rect`` is round, of the ``masks`` that came for the name of what is in it: one of them, or all that lie in it,
    such as the sausages on a grill; of what runs through the box or out of it, the piece in it. None where nothing fits, and where it
    is a wall or a sky. ``cut_edges``: where the picture goes on beyond the masks (left, top, right, bottom)."""
    def fit(mask):
        return _box_fit(mask, [n / side for n, side in zip(rect, mask.size * 2, strict=True)])

    there = [mask for mask in masks if _visible(mask, mask.getextrema()[1])]
    best = choose_box_matte(there, rect, cut_edges)
    several = [mask for mask in there if choose_box_matte([mask], rect, cut_edges) is not None]
    if len(several) > 1:
        union = choose_matte(several, None)
        best = union if fit(union) > fit(best) else best
    if best is not None and fit(best) < FILLS_BOX:
        best = None
    if best is not None and _sticks_out(_solid_box(best), rect) <= BOX_GAP:
        return best
    piece, most = None, PIECE[0]
    for mask in there:
        share = sum(mask.crop(rect).histogram()[SURE:]) / max(1, (rect[2] - rect[0]) * (rect[3] - rect[1]))
        if most <= share <= PIECE[1]:
            piece, most = mask, share
    if piece is None:
        return best
    result = Image.new("L", piece.size)
    result.paste(clean_matte(piece).crop(rect), rect[:2])
    return result


def _tight_box_matte(masks, rect):
    """A tight, unambiguous enclosure of one solid instance can use the cached full frame.

    Keep the close-up for wires, faint glass, little details and nested or clipped objects.
    """
    left, top, right, bottom = rect
    box_area = (right - left) * (bottom - top)
    best = None
    for mask in masks:
        peak = mask.getextrema()[1]
        if not _visible(mask, peak):
            continue
        level = max(8, round(0.5 * peak))
        x1, y1, x2, y2 = mask.point([0] * level + [255] * (256 - level)).getbbox()
        overlap = max(0, min(right, x2) - max(left, x1)) * max(0, min(bottom, y2) - max(top, y1))
        area = (x2 - x1) * (y2 - y1)
        fit = overlap / (area + box_area - overlap)
        if fit < 0.50:
            continue
        if best is not None or fit < 0.85 or overlap != area:
            return None
        if peak < 128 or min(x2 - x1, y2 - y1) < 64 or sum(mask.histogram()[128:]) < 0.25 * area:
            return None
        best = mask
    return best


_FRAME_LIMIT = 1536


def model_frame(image):
    """Limit full-frame inference without losing original pixels for a smaller box."""
    if max(image.size) <= _FRAME_LIMIT:
        return image
    frame = image.copy()
    frame.thumbnail((_FRAME_LIMIT, _FRAME_LIMIT), Image.Resampling.LANCZOS)
    return frame


def _loopback(host):
    """Whether ``host`` is this computer: localhost, 127.0.0.0/8 or ::1."""
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _taken(url):
    """Whether something takes a connection at ``url``'s host and port. True when that cannot be told. This
    computer is knocked on once (``KNOCK``); another computer longer, and again when it did not answer (``FAR_KNOCK``)."""
    parts = urlsplit(url)
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return True
    if not parts.hostname:
        return True
    near = _loopback(parts.hostname)
    for _knock in range(1 if near else FAR_KNOCKS):
        try:
            with socket.create_connection((parts.hostname, port), timeout=KNOCK if near else FAR_KNOCK):
                return True
        except ConnectionRefusedError:
            return False   # the computer answered that nothing listens there: a second knock changes nothing
        except OSError:
            continue   # no answer in time: the request may have been lost on the way
    return near and somebody_has(port)   # a busy computer may take longer than a knock


class _Stuck:
    """Whether a question hangs, asked by whoever waits for its answer (ComfyClient.wait_for) all the time, in the place of ``cancel``:
    it has taken HANGS times as long as the last one did, and at least LONG, while the engine has nothing else to do. Somebody had waited
    84 seconds for a bicycle; he pressed Cancel, and the same click took two. Neither what it waits behind other work counts nor the time
    in which the model is read from the disk again: another job had taken its place."""

    LONG, HANGS, LOOKS = 60.0, 10, 5.0  # s; times; s between two looks at the engine's queue

    def __init__(self, client, cancel, usual):
        self.client, self.cancel, self.limit = client, cancel, None if usual is None else max(self.LONG, self.HANGS * usual)
        self.over, self._prompt, self.since, self._looked, self._alone, self._loads = False, "", 0.0, 0.0, 0, False

    def begin(self, prompt_id):
        self._prompt, self.since, self._alone, self._loads = prompt_id, time.monotonic(), 0, False
        self._looked = self.since
        return self

    def hears(self, text):
        """What the engine says of the question meanwhile."""
        self._loads = text.startswith(LOADS)

    def __call__(self):
        now = time.monotonic()
        if self.cancel() or self.over:
            return True
        # Before the model has answered once it is being loaded, which takes minutes on a slow disk.
        if self._loads:
            self.since = now
        if self.limit is None or now - self._looked < self.LOOKS:
            return False
        self._looked = now
        try:
            waiting = [item[1] for items in self.client.queue(timeout=3.0).values() for item in items or () if len(item) > 1]
        except (ComfyApiError, AttributeError, TypeError):
            waiting = [None]  # nobody can tell
        alone = all(one == self._prompt for one in waiting)
        self.since = self.since if alone else now
        self._alone = self._alone + 1 if alone and now - self.since >= self.limit else 0
        self.over = self._alone > 1  # twice: the answer may be on its way
        return self.over


def refused(err):
    """Whether ``err`` (or what caused it) is a refused connection: nothing listens at the engine's address, so it
    stopped after it was last seen running. A wait that ran out or was interrupted is not one."""
    seen = set()
    while err is not None and id(err) not in seen:
        seen.add(id(err))
        if isinstance(err, ConnectionRefusedError) or isinstance(getattr(err, "reason", None), ConnectionRefusedError):
            return True
        if any(sign in str(err).lower() for sign in REFUSED):
            return True
        err = err.__cause__   # only what it was raised from: not whatever happened to be handled at the time
    return False


def _starts(app):
    """Whether ``ensure_running`` starts the engine when it is not running, and waits minutes for it: this computer's
    own ComfyUI, managed by Roodini. Every other engine (another computer, a tunnel, the local selection engine) is
    only asked whether it is there, which the courtesy does as well."""
    if getattr(app, "selection_helper", False):
        return False
    settings = getattr(app, "settings", None)
    may = getattr(settings, "autostart", False) or getattr(app.server, "asked", False) is True  # ServerManager.may_start
    return bool(may) and not getattr(settings, "remote_fibo", False)


def _tunnelled(app):
    """Whether the engine is reached through an SSH tunnel (a saved server with an SSH alias, or an engine routed to
    one): its address on this computer is the tunnel's, so whether that takes a connection says nothing about
    the engine itself."""
    source = getattr(app.server, "source", None)   # an engine routed to Select (engine_routes.ExternalServer)
    alias = getattr(source, "ssh_alias", None)
    if source is None and getattr(app.settings, "remote_fibo", False):
        try:
            alias = get_source(app.settings.fibo_source, getattr(app.settings, "comfy_servers", ())).ssh_alias
        except (AttributeError, ValueError):   # no source named, or one this build does not know
            alias = None
    return isinstance(alias, str) and bool(alias)


def _running(app, progress, cancel):
    """The address of the engine, for a question asked as a courtesy: it never starts an engine or waits
    for one to start. Raises ``EngineNotRunning`` when nothing serves at the engine's address, and
    ``BackendUnavailable`` when something does but does not answer: a busy engine, worth asking again.
    An engine behind an SSH tunnel is asked as a selection asks it, which may open the tunnel."""
    try:
        url = app.server.url()
    except Exception:  # noqa: BLE001 - a server that cannot say where it is is asked to make sure, as before
        url = None
    if not isinstance(url, str):
        url = None
    if _tunnelled(app):
        return _through_tunnel(app, url, progress, cancel)
    if url is not None and not _taken(url):
        raise EngineNotRunning(f"No engine is running at {url}.")
    if _starts(app):
        # The one kind of server that ensure_running would start, and wait minutes for.
        if url is not None and app.server.is_healthy(url):
            app.server.touch()  # as ensure_running does: the engine is in use, its idle time starts again
            return url
        raise BackendUnavailable(f"ComfyUI is not answering at {url}.")
    try:
        return app.server.ensure_running(progress, cancel)
    except (BackendUnavailable, GenerationCancelled):
        raise
    except (RuntimeError, OSError) as err:
        # Something took the connection but the server could not use it: worth asking again, as a busy engine is.
        raise BackendUnavailable(str(err)) from err


def _through_tunnel(app, url, progress, cancel):
    """``_running`` for an engine behind an SSH tunnel. Asked through ``ensure_running`` as before, which opens
    the tunnel when it is closed (it never starts the engine), and a failure is told by how it failed. Refused
    or closed at once, or nothing left listening once the tunnel gave up early: the engine is not running there
    (``EngineNotRunning``). A health check that ran out its time: a busy engine, worth asking again. A tunnel
    opened for the question that stayed up its whole wait without an answer, then was closed: busy
    (``EngineBusy``), as nothing more can be told from here and the patience is spent anyway."""
    opened_here = url is not None and not _taken(url)   # closed before: a tunnel up during the wait was opened for it
    started = time.monotonic()
    try:
        return app.server.ensure_running(progress, cancel)
    except GenerationCancelled:
        raise
    except (BackendUnavailable, RuntimeError, OSError) as err:
        spent = time.monotonic() - started
        if spent < QUICK:
            raise EngineNotRunning(str(err)) from err
        if opened_here and spent >= TUNNEL_WAIT:
            # ssh stayed up and the engine stayed silent (or closed each connection: from here the two look the same);
            # the tunnel is gone again, so the knock below would call it not running.
            raise EngineBusy(str(err)) from err
        if url is not None and not _taken(url):
            raise EngineNotRunning(str(err)) from err
        raise BackendUnavailable(str(err)) from err


class WeVisOne:
    """Use the configured edit server, or an optional dedicated loopback GPU for selection."""

    _listed = _answers = _parts = None
    _asking = threading.Lock()  # held while the full list of a picture's objects is asked for (_one_list)
    _said = 0.05, ""  # what the engine says of that list now, for whoever waits for the same one
    _usual = None  # s the last list took (_Stuck)

    def __init__(self, profile):
        self.config = Path(profile) / "selection-engine.json"
        self.process = None
        self._asking = threading.Lock()
        self._answers = Answers(16 * 1024 * 1024, 24)
        self.parts_missed = False
        self.part = False  # whether the last answer (``mask``) was a part of a thing, not the thing
        self.unasked = False  # it is the whole thing because a question for its parts failed, not for want of a part
        self.around = ""  # the last answer is the picture around this thing

    def _questions(self, client, name, cancel, seconds):
        if self._answers is None:
            return questions(client, name, cancel, seconds)
        return questions(client, name, cancel, seconds, answers=self._answers)

    def _stop_owned(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()

    def _client(self, app, progress, cancel, *, start=True):
        """The engine Select uses. With ``start`` False it is used only while it is already running (see
        ``_running``); a busy one raises ``BackendUnavailable``, one that is not running ``EngineNotRunning``."""
        if not getattr(app, "selection_helper", False):
            if app.settings.backend == "a1111":
                raise ValueError("Choose a ComfyUI engine to select objects with WeVisOne-VL.")
            url = app.server.ensure_running(progress, cancel) if start else _running(app, progress, cancel)
            return ComfyClient(url, timeout=30)
        # This local, optional profile is written by the installer, never by the web API.
        cfg = json.loads(self.config.read_text(encoding="utf-8-sig"))
        port = int(cfg["port"])
        if not 1 <= port <= 65535:
            raise ValueError("Invalid local selection engine port.")
        client = ComfyClient(f"http://127.0.0.1:{port}", timeout=30)
        if client.is_alive():
            return client
        if not start:
            if _taken(client.base_url):
                raise BackendUnavailable("The local selection engine is not answering.")
            raise EngineNotRunning("The local selection engine is not running.")
        root, data, python = (Path(cfg[key]).resolve(strict=True) for key in ("comfy_dir", "data_dir", "python"))
        progress(0.05, "Starting the local selection engine…")
        if self.process is None or self.process.poll() is not None:
            args = [
                str(python),
                "-u",
                str(root / "main.py"),
                "--listen",
                "127.0.0.1",
                "--port",
                str(port),
                "--base-directory",
                str(data),
                "--disable-all-custom-nodes",
                "--offline",
                "--disable-auto-launch",
            ]
            if "cuda_device" in cfg:
                args.extend(("--cuda-device", str(int(cfg["cuda_device"]))))
            with (self.config.parent / "selection-engine.log").open("ab") as log:
                self.process = subprocess.Popen(
                    args,
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            atexit.unregister(self._stop_owned)
            atexit.register(self._stop_owned)
        until = time.monotonic() + 120
        while self.process.poll() is None and time.monotonic() < until:
            if cancel():
                raise GenerationCancelled("Selection cancelled.")
            if client.is_alive(timeout=1):
                return client
            time.sleep(0.25)
        raise RuntimeError(
            "The local selection engine could not start. See selection-engine.log in the Roodini profile."
        )

    def _courtesy_client(self, app, cancel, seconds, *, start=False, progress=None):
        """The server for questions asked as a courtesy, and the seconds left for them. Only a server that
        is already running is used: nothing is started for these questions (an SSH tunnel to one may be
        opened, as for a selection), and an engine that is not
        running is given up at once (``EngineNotRunning``). One that takes connections but misses its
        health check is loading a model; it is asked again for a few seconds, then given up as busy
        (``EngineBusy``).

        With ``start``, the caller is about to start this same engine anyway (a removal on it): one that
        ``ensure_running`` would start (``_starts``) is started now, with its usual wait and ``progress``,
        and the questions get their whole ``seconds`` once it answers. One it cannot start is not running."""
        def quiet(_fraction, _text):
            return None

        started = time.monotonic()
        while True:
            try:
                client = self._client(app, quiet, cancel, start=False)
                return client, max(1.0, seconds - (time.monotonic() - started))
            except EngineNotRunning:
                if not (start and _starts(app)):
                    raise
                try:
                    return self._client(app, progress or quiet, cancel, start=True), seconds
                except GenerationCancelled:
                    raise
                except (BackendUnavailable, RuntimeError, OSError) as failed:
                    # Not started (no ComfyUI folder, its port taken by another program): as far as the
                    # look-up can tell, still not running.
                    raise EngineNotRunning(str(failed)) from failed
            except BackendUnavailable as err:
                if cancel():
                    raise
                if time.monotonic() - started >= min(PATIENCE, seconds):
                    raise EngineBusy(str(err)) from err
                time.sleep(1.0)

    def questions(self, app, cancel=lambda: False, seconds=60.0, *, start=False, progress=None, idle=False):
        """``ask`` and ``segment`` on the engine Select uses, for ``cast.find``. ``start``: the caller is about to
        start this engine anyway, so it may be started for them (see ``_courtesy_client``). ``idle``: only while that
        engine has nothing else to do, for questions that are not worth waiting behind other people's work."""
        client, left = self._courtesy_client(app, cancel, seconds, start=start, progress=progress)
        if idle and any(client.queue().values()):
            raise EngineBusy("The engine works on something else.")
        return self._questions(client, encoder(client), cancel, left)

    def whole(self, app, source, matte, described, cancel):
        """``matte`` with the parts of the object it left out (see ``whole``), or ``matte`` itself.
        A courtesy after a selection that already succeeded: whatever goes wrong, the selection stands,
        and why is written to the log. ``parts_missed`` then says whether the engine was too busy to look,
        which the artist cannot tell from an object that has no attached parts."""
        from . import whole

        self.parts_missed = False
        if bounded_subject(described):
            return matte
        try:
            client, left = self._courtesy_client(app, cancel, whole.SECONDS)
            ask, segment = self._questions(client, encoder(client), cancel, left)
            return whole.complete(source, matte, ask, segment, described, cancel) or matte
        except GenerationCancelled:
            raise
        except Exception as err:  # The object is selected. Its parts are a bonus.
            if cancel():
                raise
            # Busy: it kept missing its health check, or the questions waited out their time behind other work.
            # Not one that refused the questions: it stopped after its health check.
            self.parts_missed = isinstance(err, EngineBusy) or (
                type(err) is ComfyApiError and not err.status and not refused(err)
            )
            app.log.info("parts: skipped (%s)", err)
            return matte

    def name_of(self, app, source, extra, whole, cancel) -> str:
        """What ``extra`` is, which hangs on the thing that was picked and is ``whole`` with it: "the leash", A_PERSON, or
        "". A courtesy like ``whole``, for the words beside "Add it". The model's own name counts only if it finds that very
        place by it: the shoes of somebody on a garden hose were "blue jeans" to it, and "bird" once they were shown
        alone."""
        from . import cast

        try:
            client, left = self._courtesy_client(app, cancel, NAME_SECONDS)
            name, frame = encoder(client), model_frame(source)

            def solid(mask):
                mask = mask if mask.size == frame.size else mask.resize(frame.size, Image.Resampling.BILINEAR)
                return mask.point(lambda alpha: 255 if alpha >= SURE else 0)

            def share(of, found):
                """The share of ``of`` that ``found`` covers."""
                return ImageChops.darker(of, found).histogram()[255] / max(1, of.histogram()[255])

            place = solid(extra)
            picked = ImageChops.subtract(solid(whole), place)
            ask, segment = self._questions(client, name, cancel, left)
            # Where there are people the answer has a point or a box on them. (``_people`` counts them by their points.)
            people = segment(frame, PEOPLE) if re.search(r"<\d+><\d+>", ask(frame, PEOPLE_QUESTION)) else []
            for person in map(solid, people):
                if share(place, person) >= cast.LEADS_BACK > share(picked, person):
                    return A_PERSON
            for picture in cast.name_pictures(source, extra):
                label = WHERE.sub("", named(ask(picture, cast.NAME_PROMPT)))
                if not label:
                    continue
                label, there = the(label), Image.new("L", frame.size)
                for found in map(solid, segment(frame, label)):
                    if ImageChops.darker(found, place).getbbox():
                        there = ImageChops.lighter(there, found)
                if min(share(place, there), share(there, place)) >= cast.LEADS_BACK:
                    return label
        except GenerationCancelled:
            raise
        except Exception as err:  # noqa: BLE001 - it is offered without a name then
            if cancel():
                raise
            app.log.info("parts: no name (%s)", err)
        return ""

    def ready(self, app, cancel):
        """Whether the light can be asked for at once: EngineNotRunning where no engine runs (none is started for it),
        before anything of the picture is read in PhotoCraft."""
        self._courtesy_client(app, cancel, PATIENCE)

    def objects(self, app, source, cancel) -> list[Cut]:
        """Every object of the picture ``source``, for the light and for Make exact. Each is as large as the model saw
        the picture (``model_frame``), which its ``size`` tells. It never starts an engine (``ready``)."""
        client, _left = self._courtesy_client(app, cancel, PATIENCE)
        return self._cuts(client, model_frame(source), lambda *_: None, cancel)

    def listed(self, app, frame, progress, cancel) -> list[Cut]:
        """The same for ``frame``, a close-up in the picture's own pixels, for Make exact (exact.find): the engine is
        started where a pick would start it. A close-up never takes the place of a whole picture's list."""
        return self._cuts(self._client(app, progress, cancel), model_frame(frame), progress, cancel, cache=False)

    def deeper(self, app, source, cancel) -> tuple[list[Cut], bool]:
        """(the parts of the things in ``source`` as far as they are known, whether that is all), for the light: one more
        of PART_LISTS is asked for each time. It never starts an engine."""
        client, _left = self._courtesy_client(app, cancel, PATIENCE)
        return self._part_lists(client, encoder(client), model_frame(source), lambda *_: None, cancel, 1)

    def part_at(self, app, source, point, cancel, found=None) -> Cut | None:
        """The part that lies at ``point``, for the light, where the lists have none. ``found``: the ``steps`` there, once all the lists
        are known: then it is looked for in a closer view too, also where the smallest part is none that is sure (``doubtful``). It
        never starts an engine."""
        client, _left = self._courtesy_client(app, cancel, PATIENCE)
        name = encoder(client)
        part = self._part_here(client, name, model_frame(source), point, cancel) if found is None or len(found) < 2 else None
        return part if part is not None or found is None else self._part_closer(client, name, source, point, found, cancel)

    def _part_lists(self, client, name, frame, progress, cancel, more):
        """(the parts on PART_LISTS as far as they are known, whether every list is), after asking for ``more`` lists."""
        pixels, data = fingerprint(frame)
        if self._parts is None:
            self._parts = Answers(48 * 1024 * 1024, 6 * len(PART_LISTS))
        found = []
        for words in PART_LISTS:
            key = (client.base_url, name, pixels, "parts", words)
            cuts = self._parts.cuts(key)
            if cuts is None and not more:
                return found, False
            if cuts is None:
                more -= 1
                with self._one_list(cancel, progress):
                    cuts = self._parts.cuts(key)  # the light's question and a click's are the same one, as for the things
                    if cuts is None:
                        masks = self._ask(client, key, frame, data, progress, cancel, None, PART_LENGTH)
                        cuts = [Cut(without_specks(mask)) for mask in masks if is_part(mask)]
                        self._parts.keep(key, cuts)
            found += cuts
        return found, True

    def _part_here(self, client, name, frame, point, cancel):
        """The part at ``point``, asked for by the place itself, or None."""
        _ask, segment = self._questions(client, name, cancel, 30.0)
        x, y = (min(999, round(n * 1000)) for n in point)
        masks = [without_specks(mask) for mask in segment(frame, PART_HERE.format(x=x, y=y)) if is_part(mask)]
        number = choose(masks, point)
        return None if number is None else Cut(masks[number])

    def _part_closer(self, client, name, source, point, found, cancel):
        """What the model calls the thing at ``point`` in a closer view, found there by that name (CLOSER), smaller than the last of the
        steps ``found`` there, or None."""
        ask, segment = self._questions(client, name, cancel, 60.0)
        frame, last, best = model_frame(source).size, next((one for one in reversed(found) if one is not None), None), None
        for share in CLOSER:
            x1, y1, x2, y2 = box = close_up(source.size, point, share)
            view = source.crop(box)
            more = max(1.0, ENLARGED / max(view.size))
            view = model_frame(view.resize(tuple(round(n * more) for n in view.size), Image.Resampling.LANCZOS) if more > 1 else view)
            at = (point[0] * source.width - x1) / (x2 - x1), (point[1] * source.height - y1) / (y2 - y1)
            label = named(ask(view, POINT_QUESTION.format(x=min(999, round(at[0] * 1000)), y=min(999, round(at[1] * 1000)))))
            masks = segment(view, f"the {label}") if label else []
            number = choose(masks, at)
            if number is None or cut_off(masks[number], (x1 > 0, y1 > 0, x2 < source.width, y2 < source.height)) > 1:
                continue
            full = Image.new("L", source.size)
            full.paste(masks[number].resize((x2 - x1, y2 - y1), Image.Resampling.BILINEAR), (x1, y1))
            full = without_specks(full if full.size == frame else full.resize(frame, Image.Resampling.BOX))
            if is_part(full) and not unsure(full) and (last is None or _size(full) <= SMALLER * _size(last)):
                best = last = Cut(full)
                if _size(best) <= BROAD * best.width * best.height:
                    break  # else it is the same mask once more, a little tighter: the next view may have the grille on it
        return best

    def _cuts(self, client, frame, progress, cancel, *, cache=True):
        """The list of objects of ``frame`` as the cut-outs that are kept of it, asked for where none are."""
        name = encoder(client)
        key = (client.base_url, name, fingerprint(frame)[0], "instances", DEFAULT_QUERY)

        def kept():
            answers = (self._listed, self._answers)
            return next((cuts for cuts in (a.cuts(key) for a in answers if a is not None) if cuts is not None), None)

        found = kept()
        if found is None:
            masks = self._instances(client, name, frame, DEFAULT_QUERY, progress, cancel, cache=cache)
            found = kept()
            if found is None:  # nothing to keep, or too much of it
                found = [Cut(mask) for mask in masks]
        return found

    def mask(self, app, source, query, point, progress, cancel, *, box=None, lit=None, depth=0):
        """The object a click at ``point``, a ``box`` or the words ``query`` mean, as a mask. ``lit``: the object that
        was lit under the click, one of ``objects``: exactly that one, and no engine is asked. ``depth``: how deep a
        click goes into the thing it hits (``at_depth``). ``part`` then says whether a part was found, or the thing."""
        self.part, self.unasked, self.around = False, False, ""
        if lit is not None:
            return lit.clean()
        client = self._client(app, progress, cancel)
        name = encoder(client)
        if depth > 0 and point is not None and query == DEFAULT_QUERY:
            part = self._part(client, name, source, point, depth, progress, cancel)
            if part is not None:
                self.part = True
                return part
        behind = surroundings(query) if point is None and box is None and not ordered_selection(query) else None
        if behind is not None:
            return self._around(client, name, app, source, behind, progress, cancel)
        if box is None:
            frame = model_frame(source)
            group = counted_position(query) if point is None else None
            ordered = ordered_selection(query) if point is None and not group else None
            if group or ordered:
                noun = ordered.noun if ordered else group[2]
                listed = self._instances(client, name, frame, f"all {noun}", progress, cancel)
                chosen = ordered.choose(listed) if ordered else counted_masks(listed, group[0], group[1])
                if chosen:
                    return _clear_openings(frame, choose_matte(chosen, None))
                progress(0.3, "Checking the requested group…")
            # A specific fallback can use the smaller answers cache. Keep the
            # full list for another rank or count on the same picture.
            masks = self._instances(client, name, frame, query, progress, cancel, cache=not (group or ordered))
            if point is None:
                # An explicit singular position can be lost when the model grounds
                # every instance of the noun. A normal description keeps the union.
                where = position(query)
                if where:
                    one = at_position(masks, where[0])
                    if one is not None:
                        return clean_matte(one)
                try:
                    return choose_matte(masks, None)
                except NothingFound:
                    # Try once only. Do not discard colour, relative position, part,
                    # count or exclusions in pursuit of just any matching object.
                    subject = where[1] if where else request_subject(query)
                    if not subject or query == subject:
                        raise
                    progress(0.3, "Checking the object description…")
                    masks = self._instances(client, name, frame, subject, progress, cancel, cache=False)
                    if where:
                        one = at_position(masks, where[0])
                        if one is None:
                            raise
                        return clean_matte(one)
                    return choose_matte(masks, None)
            try:
                listed = choose_matte(masks, point)
            except NothingFound:
                if query != DEFAULT_QUERY:
                    raise
                found = self._under_click(client, name, source, point, progress, cancel)
                if found is None:
                    raise
                return found
            if query != DEFAULT_QUERY:
                return listed
            found = self._on_it(client, name, frame, point, listed, progress, cancel)
            self.part = depth > 0 and found is not listed
            return found

        found = self._in_box(client, name, source, query, box, progress, cancel)
        if query == DEFAULT_QUERY and (found is None or _box_fit(found, box) < BOX_FIT):
            frame = model_frame(source)
            people = self._people(client, name, frame, progress, cancel)
            person = choose_box_matte(people, box_pixels(frame.size, box))
            if person is not None and (found is None or _box_fit(person, box) > _box_fit(found, box)):
                found = person
            if found is None or not _held(found, box):
                part = self._part_in_box(client, name, frame, box, found, progress, cancel,
                                         ask=found is None or _box_fit(found, box) < BOX_FIT)
                if part is not None:
                    self.part = True
                    return part
                named_so = self._named_in_box(client, name, source, box, progress, cancel)
                if named_so is not None and (found is None or _box_fit(named_so, box) > _box_fit(found, box)):
                    self.part = True  # nothing hangs on it: the box says how much is meant
                    return named_so
        if found is None:
            raise NothingFound("No object found in that box. Draw a box around the whole object or describe it.")
        return found

    def named_at(self, app, source, words, point, lit, progress, cancel):
        """(the thing called ``words`` that lies under a click at ``point``, what else the click may have meant), or (None,
        None) where no such thing is there. The second is ("person", Cut) for what somebody wears, ("all", Cut) where another,
        larger thing was ``lit`` there, else None. A name that finds nothing is no failure: the click then counts as ever."""
        progress(0.1, "Looking for what you wrote…")
        try:
            client = self._client(app, progress, cancel)
            _ask, segment = self._questions(client, encoder(client), cancel, 60.0)
            frame = model_frame(source)
            masks = segment(frame, words)
            found = self._under(masks, point)
            if found is not None and named_thing.several(words):  # "the windows": a click on one means all of them, as a search does
                found = choose_matte(masks, None)
            if found is None or sum(found.histogram()[SURE:]) > FILLS * found.width * found.height:
                return None, None
            person = self._under(segment(frame, "the person"), point)
            if person is not None and _larger_than(person, found):
                return found, ("person", Cut(person))
            if lit is not None and _larger_than(lit, found):
                return found, ("all", Cut(lit.clean()))  # as a click on what is lit takes it
            return found, None
        except GenerationCancelled:
            raise
        except Exception as err:  # noqa: BLE001 - what the click finds is there without it
            if cancel():
                raise
            app.log.info("select: not looked for by its name (%s)", err)
            return None, None

    @staticmethod
    def _under(masks, point):
        """The one of ``masks`` that is under ``point``, not only near it, or None."""
        try:
            found = choose_matte(masks, point)
        except NothingFound:
            return None
        at = min(found.width - 1, int(point[0] * found.width)), min(found.height - 1, int(point[1] * found.height))
        return found if found.getpixel(at) >= SURE else None

    def _around(self, client, name, app, source, thing, progress, cancel):
        """The picture around ``thing``, or around its main subject for "": all but what the words find."""
        if not thing:
            progress(0.1, "Looking for what stands in front…")
            ask, _segment = self._questions(client, name, cancel, 120.0)
            label = named(ask(model_frame(source), SUBJECT_QUESTION))
            if not label or surroundings(label) is not None:
                raise NothingFound(NO_SUBJECT)
            thing, along = the(label), True
        else:
            along = False  # who names it means just that
        found = self.mask(app, source, thing, None, progress, cancel)
        if sum(found.histogram()[SURE:]) > FILLS * found.width * found.height:
            raise NothingFound(NO_SUBJECT)
        if along:
            found, thing = self._with_its_carrier(client, name, app, source, thing, found, progress, cancel)
        self.around = thing
        return ImageChops.invert(found)

    def _with_its_carrier(self, client, name, app, source, thing, found, progress, cancel):
        """The matte ``found`` of the main subject ``thing`` with what it sits on, rides or holds, and both names (CARRIER_QUESTION). A
        courtesy: whatever goes wrong, the thing alone stays."""
        try:
            frame = model_frame(source)
            ask, _segment = self._questions(client, name, cancel, 30.0)
            named_so, word = carrier(ask(frame, CARRIER_QUESTION.format(thing=thing)))
            if not word or word in thing.casefold().split():
                return found, thing

            def solid(matte):
                matte = matte if matte.size == found.size else matte.resize(found.size, Image.Resampling.BILINEAR)
                return matte.point(lambda alpha: 255 if alpha >= SURE else 0)

            def count(matte):
                return matte.histogram()[255]

            mine, whole = solid(found), found
            near = mine.filter(ImageFilter.MaxFilter(1 + 2 * max(1, round(max(found.size) / 80))))
            for matte in self._instances(client, name, frame, f"the {named_so}", progress, cancel):
                more = ImageChops.subtract(solid(matte), mine)
                if count(ImageChops.darker(near, more)) > 20 and count(more) <= LARGEST_CARRIER * found.width * found.height:
                    matte = clean_matte(matte)
                    whole = ImageChops.lighter(whole, matte if matte.size == found.size else matte.resize(found.size, Image.Resampling.BILINEAR))
            if whole is found or sum(whole.histogram()[SURE:]) > FILLS * found.width * found.height:
                return found, thing
            return whole, f"{thing} and the {word}"
        except GenerationCancelled:
            raise
        except Exception as err:  # noqa: BLE001 - the thing is found, and that is what was asked for
            if cancel():
                raise
            app and app.log.info("select: not looked for what carries it (%s)", err)
            return found, thing

    def _part(self, client, name, source, point, depth, progress, cancel):
        """The part a click at ``point`` takes at ``depth``, or None where nothing smaller than the whole thing is found
        there. No more lists of parts are asked for than that takes; what is at the place itself is asked last, and then closer."""
        frame = model_frame(source)
        whole = self._instances(client, name, frame, DEFAULT_QUERY, progress, cancel)
        parts, every = self._part_lists(client, name, frame, progress, cancel, 0)  # what is known already
        found = steps(whole, parts, point, every=every)
        try:
            while len(found) <= depth and not every:
                progress(0.3, LOOKING_DEEPER)
                parts, every = self._part_lists(client, name, frame, progress, cancel, 1)
                found = steps(whole, parts, point, every=every)
            if len(found) < 2:
                here = self._part_here(client, name, frame, point, cancel)
                found = steps(whole, [] if here is None else [here], point)
            # Where not even a thing is known the click looks for one (_under_click).
            if (len(found) < 2 and found[0] is not None) or (depth >= DEEPEST and doubtful(found, parts, point)):
                progress(0.5, LOOKING_DEEPER)
                closer = self._part_closer(client, name, source, point, found, cancel)
                if closer is not None:
                    found = steps(whole, [*parts, closer], point)
        except GenerationCancelled:
            raise
        except Exception:  # a part is a wish: the whole thing is known, so the click still selects something
            if cancel() or found[0] is None:
                raise
            self.unasked = True
        return clean_matte(at_depth(found, depth)) if len(found) > 1 else None

    def _part_in_box(self, client, name, frame, box, found, progress, cancel, *, ask):
        """The part of something that a drawn box is round, better than ``found`` is (what the things have there, or
        None), or None. Without ``ask`` only among the parts that are known. Measured 2026-12-29 with a box round each of
        95 parts: 82 of them are found so, and 27 without the lists."""
        parts, every = self._part_lists(client, name, frame, progress, cancel, 0)
        while True:
            part = choose_box_matte(parts, box_pixels(frame.size, box))
            if part is not None and (_box_fit(part, box) >= BOX_FIT or _spans(part, box)) and (
                    found is None or _box_fit(part, box) > _box_fit(found, box)):
                return part
            if every or not ask:
                return None
            progress(0.3, LOOKING_DEEPER)
            try:
                parts, every = self._part_lists(client, name, frame, progress, cancel, 1)
            except GenerationCancelled:
                raise
            except Exception:  # what the things have there stands, as without this question
                if cancel():
                    raise
                return None

    def _named_in_box(self, client, name, source, box, progress, cancel):
        """What the model calls the thing in a drawn box, found there by that name, or None: in the box and a little around it,
        enlarged, where the model sees more of it than in the whole picture. Of a hose that runs through the box, the piece in it."""
        left, top, right, bottom = box_pixels(source.size, box)
        pad = max(2, round(BESIDE * max(right - left, bottom - top)))
        x1, y1, x2, y2 = max(0, left - pad), max(0, top - pad), min(source.width, right + pad), min(source.height, bottom + pad)
        frame = source.crop((x1, y1, x2, y2))
        if max(frame.size) < ENLARGED:
            more = ENLARGED / max(frame.size)
            frame = frame.resize(tuple(max(1, round(n * more)) for n in frame.size), Image.Resampling.LANCZOS)
        frame = model_frame(frame)
        across, down = frame.width / (x2 - x1), frame.height / (y2 - y1)
        rect = (int((left - x1) * across), int((top - y1) * down),
                min(frame.width, round((right - x1) * across)), min(frame.height, round((bottom - y1) * down)))
        progress(0.6, LOOKING_DEEPER)
        try:
            ask, segment = self._questions(client, name, cancel, 120.0)
            spots = [min(999, round(1000 * n / side)) for n, side in zip(rect, frame.size * 2, strict=True)]
            label = named(ask(frame, IN_BOX_QUESTION.format(*spots)))
            masks = segment(frame, f"the {label}") if label else []
        except GenerationCancelled:
            raise
        except Exception:  # what was found before it stands, or that nothing was
            if cancel():
                raise
            return None
        found = in_box(masks, rect, (x1 > 0, y1 > 0, x2 < source.width, y2 < source.height))
        if found is None:
            return None
        result = Image.new("L", source.size)
        result.paste(found.resize((x2 - x1, y2 - y1), Image.Resampling.BILINEAR), (x1, y1))
        return result

    def parts(self, app, source, progress, cancel, more) -> tuple[list[Cut], bool]:
        """(the parts of the things in ``source`` that are known, whether that is all), after asking for ``more`` of
        PART_LISTS, for Make exact (exact.find): the engine is started where a pick would start it."""
        client = self._client(app, progress, cancel)
        return self._part_lists(client, encoder(client), model_frame(source), progress, cancel, more)

    def _in_box(self, client, name, source, query, box, progress, cancel):
        """What the model's list of objects has in a drawn box, or None."""
        # Keep surrounding context. For a small item this crop uses the original document
        # pixels, before the full image would be reduced to the model's input limit.
        width, height = source.size
        left, top, right, bottom = box_pixels(source.size, box)
        pad = max(16, math.ceil(max(right - left, bottom - top) / 2))
        x1, y1, x2, y2 = max(0, left - pad), max(0, top - pad), min(width, right + pad), min(height, bottom + pad)
        crop_size = x2 - x1, y2 - y1
        if crop_size[0] * crop_size[1] < 0.75 * width * height:
            frame = model_frame(source.crop((x1, y1, x2, y2)))
            if query == DEFAULT_QUERY and self._listed is not None and max(source.size) <= _FRAME_LIMIT:
                if cancel():
                    raise GenerationCancelled("Selection cancelled.")
                warm = self._warm_box(client, name, source, frame, (left, top, right, bottom))
                if warm is not None:
                    return warm
            crop_box = (
                (left - x1) / crop_size[0],
                (top - y1) / crop_size[1],
                (right - x1) / crop_size[0],
                (bottom - y1) / crop_size[1],
            )
            masks = self._instances(client, name, frame, query, progress, cancel, cache=False)
            matte = choose_box_matte(masks, box_pixels(frame.size, crop_box), (x1 > 0, y1 > 0, x2 < width, y2 < height))
            if matte is not None:
                if matte.size != crop_size:
                    matte = matte.resize(crop_size, Image.Resampling.BILINEAR)
                result = Image.new("L", source.size)
                result.paste(matte, (x1, y1))
                return result
            progress(0.1, "Checking the full image for the boxed object…")

        frame = model_frame(source)
        return choose_box_matte(self._instances(client, name, frame, query, progress, cancel),
                                box_pixels(frame.size, box))

    def _people(self, client, name, frame, progress, cancel, *, known=False):
        """The people of the picture ``frame``, for a click or a box that its list of objects does not explain. None
        where the engine says there are none, does not answer in PEOPLE_WAIT, or cannot answer in words. ``known``: only
        what an earlier click has brought, without a question."""
        if known and (self._listed is None or self._listed.get(
                (client.base_url, name, fingerprint(frame)[0], "instances", PEOPLE)) is None):
            return []
        try:
            ask, _segment = self._questions(client, name, cancel, PEOPLE_WAIT)
            told = " ".join(re.findall(r"<point>(.*?)</point>", ask(frame, PEOPLE_QUESTION), re.DOTALL))
            spots = [(min(int(x), 999) / 1000, min(int(y), 999) / 1000) for x, y in re.findall(r"<(\d+)><(\d+)>", told)]
            if not spots:
                return []
            found = self._instances(client, name, frame, PEOPLE, progress, cancel)
            if len(found) > 2 * len(spots):
                return []
            return [one for one in found if any(choose([one], spot) is not None for spot in spots)]
        except GenerationCancelled:
            raise
        except Exception:  # noqa: BLE001 - only the list and the close-ups are left then, as without this question
            if cancel():
                raise
            return []

    def _warm_box(self, client, name, source, crop, rect):
        """Look only in the local cache. Never ask for a full image just to try this shortcut."""
        key = (client.base_url, name, fingerprint(source)[0], "instances", DEFAULT_QUERY)
        saved = self._listed.get(key)
        if saved is None:
            return None
        matte = _tight_box_matte(saved[1], rect)
        if matte is None:
            return None
        # An earlier answer to exactly this crop takes precedence.
        crop_key = (client.base_url, name, fingerprint(crop)[0], "instances", DEFAULT_QUERY)
        if self._answers is not None and self._answers.get(crop_key) is not None:
            return None
        # The solid core can fit while a second, translucent object survives
        # the haze cleanup far outside the box. Give the close-up its usual
        # chance instead of clipping that second shape into a partial object.
        cleaned = clean_matte(matte)
        bounds = cleaned.getbbox()
        if bounds is None:
            return None
        left, top, right, bottom = rect
        x1, y1, x2, y2 = bounds
        if max(left - x1, top - y1, x2 - right, y2 - bottom) > 3:
            return None
        return cleaned

    def _on_it(self, client, name, frame, point, listed, progress, cancel):
        """The thing at a click when the listed object under it is the picture's main subject: a small
        thing on it (an earring, a printed logo) that the model names when asked what is at the point.
        Otherwise, and when there is no answer, the listed object."""
        area = sum(listed.histogram()[128:])
        if area < SUBJECT * listed.width * listed.height:
            return listed
        progress(0.5, "Asking what is at that point…")
        try:
            ask, segment = self._questions(client, name, cancel, 30.0)
            label = named(ask(frame, POINT_QUESTION.format(x=round(point[0] * 1000), y=round(point[1] * 1000))))
            if label:
                asked = choose_matte(segment(frame, f"the {label}"), point)
                # Much smaller than the subject: a thing on it. Larger: a piece of it (a shirt, of a person).
                if 0 < sum(asked.histogram()[128:]) <= SMALL * area:
                    return asked
        except GenerationCancelled:
            raise
        except Exception:  # If there is no answer or match, the listed object stands.
            if cancel():
                raise
        return listed

    def _person(self, client, name, frame, point, progress, cancel, **known):
        """The person at a click, or None."""
        people = self._people(client, name, frame, progress, cancel, **known)
        found = choose(people, point)
        return None if found is None else clean_matte(people[found])

    def _under_click(self, client, name, source, point, progress, cancel):
        """The object at a click that none of the picture's listed objects is under, or None.
        First the same question about a close-up around the click, which finds whole objects the
        full picture's list left out, and about a wider one when the first cuts the object off.
        Then whether a person is there (``_people``). Then the model is asked what is at the point, and
        that is selected, unless it is only a piece of what a close-up showed (a shirt, of a man the
        close-up cut at the knees). What a close-up cuts off at two sides or more is a square of
        something large, a wall or the ground, and no object: that is never selected."""
        width, height = source.size
        whole_frame = model_frame(source)
        person = self._person(client, name, whole_frame, point, progress, cancel, known=True)
        if person is not None:
            return person
        part, cuts = None, 0
        for share in CLOSE_UPS:
            x1, y1, x2, y2 = close_up(source.size, point, share)
            if (x2 - x1) * (y2 - y1) >= 0.75 * width * height:
                break
            progress(0.3, "Looking closer at that point…")
            frame = model_frame(source.crop((x1, y1, x2, y2)))
            local = ((point[0] * width - x1) / (x2 - x1), (point[1] * height - y1) / (y2 - y1))
            try:
                matte = choose_matte(self._instances(client, name, frame, DEFAULT_QUERY, progress, cancel, cache=False), local)
            except NothingFound:
                if part is None:
                    break  # nothing there at this scale: a wider look will not show more of it
                continue
            found = Image.new("L", source.size)
            found.paste(matte if matte.size == (x2 - x1, y2 - y1) else matte.resize((x2 - x1, y2 - y1), Image.Resampling.BILINEAR), (x1, y1))
            cuts = cut_off(matte, (x1 > 0, y1 > 0, x2 < width, y2 < height))
            if not cuts:
                return found
            part = found
        if cuts > 1:
            part = None
        frame = whole_frame
        person = self._person(client, name, frame, point, progress, cancel)
        if person is not None:
            return person
        progress(0.5, "Asking what is at that point…")
        try:
            ask, segment = self._questions(client, name, cancel, 30.0)
            label = named(ask(frame, POINT_QUESTION.format(x=round(point[0] * 1000), y=round(point[1] * 1000))))
            if label:
                asked = choose_matte(segment(frame, f"the {label}"), point)
                if part is None:
                    return asked
                whole = asked if asked.size == source.size else asked.resize(source.size, Image.Resampling.BILINEAR)
                # The larger of the two is the object: a name can be a piece of it, a close-up can show a piece of it.
                return whole if sum(whole.histogram()[128:]) >= sum(part.histogram()[128:]) else part
        except GenerationCancelled:
            raise
        except Exception:  # If there is no answer or match, keep what the close-up showed.
            if cancel():
                raise
        return part

    def _instances(self, client, name, source, query, progress, cancel, *, cache=True):
        if cancel():
            raise GenerationCancelled("Selection cancelled.")
        pixels, data = fingerprint(source)
        key = (client.base_url, name, pixels, "instances", query)
        # Close-ups and attached parts can never evict the often expensive full list.
        if cache and self._listed is None:
            self._listed = Answers(48 * 1024 * 1024, 6)
        answers = self._listed if cache else self._answers
        if answers is not None:
            saved = answers.get(key)
            if saved is not None:
                return saved[1]
        if cache:
            with self._one_list(cancel, progress):
                # The light's question and a click's are the same one: whoever comes second finds the answer here.
                saved = answers.get(key)
                if saved is not None:
                    return saved[1]

                def tell(fraction, text):
                    self._said = fraction, text
                    progress(fraction, text)

                return self._ask(client, key, source, data, tell, cancel, answers)
        return self._ask(client, key, source, data, progress, cancel, answers)

    @contextmanager
    def _one_list(self, cancel, progress=lambda *_: None):
        """One question for a full list at a time. A click that waits for the light's says meanwhile what the engine
        says of that one: that others are first, or that the model is being loaded."""
        lock, told = self._asking, ""
        while not lock.acquire(timeout=0.05):
            if cancel():
                raise GenerationCancelled("Selection cancelled.")
            fraction, text = self._said
            if text != told:
                told = text
                progress(fraction, text or "Finding the object…")
        try:
            yield
        finally:
            self._said = 0.05, ""
            lock.release()

    def _ask(self, client, key, source, data, progress, cancel, answers, length=1024):
        """``_instances``, asked of the engine; what it answers is kept in ``answers`` under ``key``."""
        _url, name, _pixels, _kind, query = key
        data = data or png(source)
        digest = hashlib.sha256(data).hexdigest()
        path = client.upload_image(f"{digest}.png", data, subfolder=SELECTION_UPLOADS)
        stuck = _Stuck(client, cancel, self._usual)

        def tell(fraction, text):
            stuck.hears(text)
            progress(fraction, text)

        for attempt in (1, 2):
            if cancel():
                raise GenerationCancelled("Selection cancelled.")
            prompt_id = client.queue_prompt(workflow(name, path, query, length))
            begun = time.monotonic()
            try:
                history = client.wait_for(
                    prompt_id,
                    1,
                    time.monotonic() + 360,
                    progress=tell,
                    cancel=stuck.begin(prompt_id) if attempt == 1 else cancel,
                    wait_for_queue=True,
                    shared_queue=True,
                )
                self._usual = time.monotonic() - (stuck.since if attempt == 1 else begun)
                break
            except ComfyExecutionError as err:
                if attempt == 2 or not err.is_loader_exhausted:
                    raise
                client.clear_cache()  # the server can load pictures again; ask once more
            except ComfyApiError:
                if attempt == 2 or not stuck.over or cancel():
                    raise
                progress(0.1, ONCE_MORE)
        outputs = history.get("outputs", {}).get("5", {}).get("images", [])
        masks = _preview_masks(client, outputs, source.size, cancel)
        if answers is not None and any(_visible(m, m.getextrema()[1]) for m in masks):
            answers.put(key, "", masks)
        return masks
