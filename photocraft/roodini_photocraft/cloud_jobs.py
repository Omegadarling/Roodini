# SPDX-License-Identifier: Apache-2.0
"""Optional cloud routes. Keep document guards and PhotoCraft's single-commit path in Service."""

from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageOps, ImageStat

from roodini.app import GENERATE_SIZE
from roodini.backend import GenerationCancelled
from roodini.config import model_visible
from roodini.geometry import Rect

from . import cast, cloud_advice, cloud_http, cloud_images, cloud_route, generate, local_text, outpaint, recolor
from .bridge import PCLayer
from .cloud_settings import PROVIDERS

_MAX_PIXELS = 20_000_000
_LEAST_EDIT = 0.005  # Automatic keeps smaller edits on the measured local paths
_REMOVAL = 0.12, 0.98  # the shares of the picture an Automatic removal may send
# A removal's shadow and reflection steps can each add up to three times the selection (cast.LARGEST), with soft rims.
# Before the run, a selection this many times smaller than the least share may still be sent.
_GROWTH = 1 + 3 * cast.LARGEST
_REMOVE = (
    "Remove the selected object completely. Continue the surrounding background, structure, light and "
    "texture naturally. Do not replace it with another object. Preserve everything outside the mask."
)
# Edit with no selection, or with Whole picture chosen, where Automatic has no paid service that changes a whole
# picture: nothing on the artist's computers makes one.
NO_WHOLE = ("Automatic has no paid service that changes the whole picture. Make a selection, or choose a cloud model "
            "that changes the whole picture.")
REMAINS = "Part of it may still be there. If so, press Discard, paint a little over its edge and press Remove again."
REFERENCES_CHANGED = "The references changed. Add a reference or refresh the list."


def _shape_ok(size):
    return min(size) > 0 and max(size) <= 8192 and size[0] * size[1] <= _MAX_PIXELS


def manual_id(params):
    """Identify both Model and Remove's separate Method field. Reject ambiguous paid requests."""
    model, method = params.get("model"), params.get("removal")
    explicit = next((s for s in (model, method) if isinstance(s, str) and s.startswith("cloud:")), "")
    if not explicit:
        return ""
    if type(params.get("remove", False)) is not bool:
        raise ValueError("Choose Edit or Remove before running a cloud model.")
    if "adviceKey" in params:
        raise ValueError("Choose either Automatic or a cloud model.")
    if params.get("remove"):
        if model not in (None, "", "active", explicit) or method not in (None, "", "default", explicit):
            raise ValueError("Choose one removal method.")
    elif method:
        raise ValueError("Choose Remove to run a cloud removal method.")
    return explicit


def _manual_controls(params):
    if type(params.get("variations", 1)) is not int or params.get("variations", 1) != 1:
        raise ValueError("Choose one result for a cloud model you picked.")
    # Reference pictures go only to a model that takes that many (check_references, and again before sending).
    if params.get("generation_settings"):
        raise ValueError("Local generation settings cannot be applied to cloud models.")
    if params.get("seed", -1) != -1 or str(params.get("negative", "")).strip() or params.get("strength") not in (None, 1.0):
        raise ValueError("Cloud models require a random seed, no negative prompt and default strength.")


def prepare_manual(svc, kind, params):
    """Validate explicit paid choices before changing local settings or starting a worker."""
    from .canvas_work import CanvasRequest, get_request

    model = manual_id(params)
    if kind not in (generate.KIND, "fill", "expand") or (params.get("remove") and kind != "fill"):
        raise ValueError("This operation does not support manual cloud models.")
    _manual_controls(params)
    if not params.get("remove") and not isinstance(params.get("prompt", ""), str):
        raise ValueError("Describe the picture or change you want.")
    if kind == "expand":
        # A browser supplies four margins. Use the same guarded in-memory canvas as the native toolbar.
        margins = tuple(params.get(side, 0) for side in ("left", "top", "right", "bottom"))
        params["_canvas_request"] = CanvasRequest(margins=margins)
        params["prompt"] = params.get("prompt", "").strip() or "outpaint"
        kind = "fill"
    request = get_request(params)
    whole = check_whole(svc, kind, params, manual=True)
    if params.get("remove"):
        params["removal"] = model
        task = "remove"
    elif kind == generate.KIND:
        task = "generate"
    elif request and request.margins:
        task = "outpaint"
    else:
        task = "instruct" if whole else "edit"
    if task != "remove" and not params.get("prompt", "").strip():
        raise ValueError("Describe the picture or change you want.")
    pictures = task != "generate" or params.get("useReferences") is True
    # Edit may actually be outpainting an empty border. Recheck the exact task after reading the selection.
    if task == "edit":
        try:
            svc.cloud.manual(model, "edit")
        except ValueError:
            svc.cloud.manual(model, "outpaint")
    else:
        svc.cloud.manual(model, task, pictures=pictures)
    params["model"] = model
    params["_cloud_task"] = task
    return kind


def check_whole(svc, kind, params, *, manual):
    """Whether this Edit changes the whole picture by an instruction (``wholePicture``, sent for Edit with no
    selection or with Whole picture chosen), refusing it where nothing can: a removal, an Expand, a local model, or
    Automatic's + More (which stays on the artist's computers)."""
    from .canvas_work import get_request
    from .edit_plan import AUTO_EDIT

    whole = params.get("wholePicture", False)
    if type(whole) is not bool:
        raise ValueError("Whole picture must be on or off.")
    if not whole or kind == generate.KIND:
        return False
    request = get_request(params)
    if kind != "fill" or params.get("remove") or (request and request.margins):
        raise ValueError("Only Edit changes the whole picture by an instruction.")
    if not manual and (params.get("model") != AUTO_EDIT or getattr(svc, "layers", None)):
        raise ValueError("Make a selection to edit with this model.")
    return True


def check_references(svc, kind, params):
    """After the service froze the reference pictures: a cloud model is sent them only when it takes that many for
    its task, and only with the switch that allows sending pictures (CloudSettings.manual). Over its limit the run
    is refused with the limit said; the Edit card offers Run without references, as for a local model."""
    from . import cloud_models

    references = params.get("_reference_images") or ()
    if params.get("useReferences") and not references:
        raise ValueError(REFERENCES_CHANGED)
    if not references:
        return
    task = params.get("_cloud_task", "")
    row = svc.cloud.manual(manual_id(params), task, pictures=True)
    limit = (row.get("references") or {}).get(task, 0)
    if len(references) > limit:
        raise ValueError(cloud_models.references_words(limit))


def _ready(service, p, seed, variations, *, images):
    config = getattr(service, "cloud", None)
    model = manual_id(p)
    if model:
        _manual_controls(p)
        if seed != -1 or variations != 1:
            raise ValueError("Choose one result and a random seed for cloud models.")
        if config is None:
            raise ValueError("Set up the selected cloud provider first.")
        revision, keys = config.snapshot(images)
        if not keys:
            if images:
                raise ValueError("Enable the cloud provider, add its key and allow sending the image and mask.")
            raise ValueError("Enable the cloud provider and add its key.")
        return _ManualSession(service, revision, keys, model)
    if config is None or not cloud_route.eligible(p, seed, variations):
        return None  # Automatic sends no reference pictures: it stays on the artist's computers with them
    # Automatic's own switch covers the renderer and the text advisor: with it off nothing leaves this computer.
    revision, keys = config.snapshot(images, automatic=True)
    if not keys or (images and not set(keys).intersection(cloud_images.SENDS_PICTURES)):
        return None
    return _Session(service, revision, keys)


def automatic_providers(keys, task, prompt, size=None, *, share=None, local=None, edge=False, wider=False):
    """The paid providers an eligible Automatic job may use, by name and advisor first, or () where it stays on this
    computer. For the card before a run: it reads no pixels and sends nothing. ``share`` is the share of the picture
    inside the selection's bounds, the most the selection can cover; ``edge`` says the bounds reach the canvas's rim,
    where an Edit can turn out to fill empty margins; ``wider`` says a removal's shadow and reflection steps may still
    grow its selection (``_GROWTH``). It may name a provider for a job that stays local, not the reverse."""
    if not keys or (size is not None and not _shape_ok(size)):
        return ()
    prompt = str(prompt or "").strip()
    tasks = []
    if task == "generate" and prompt:
        tasks = ["generate"]
    elif task == "remove" and (share is None or share >= _REMOVAL[0] / (_GROWTH if wider else 1)):
        tasks = ["remove"]
    elif task == "edit" and prompt:
        local_path = recolor._instructions(prompt) or local_text.request(prompt)
        if (share is None or share >= _LEAST_EDIT) and not local_path:
            tasks.append("edit")
        if edge:
            tasks.append("outpaint")
    elif task == "instruct" and prompt:
        tasks = ["instruct"]
    advisor = next((name for name in cloud_advice.ADVISORS if name in keys), None)
    used = []
    for job in tasks:
        nearby = local if job == "generate" and advisor else None
        # fill() lets Magnific expand only a selection that holds all of the empty canvas, which only the pixels tell.
        for rectangular in (True, False) if job == "outpaint" else (True,):
            options, choice = cloud_route.options(keys, job, prompt, local=nearby, shape=size or (1024, 1024),
                                                  rectangular=rectangular)
            if len(options) < cloud_route.least(job):
                continue  # _Session.attempt asks no one
            asked = _advised(advisor, job, prompt, options)
            for name in [advisor, *options] if asked else [choice]:
                if name in PROVIDERS and name not in used:
                    used.append(name)
    return tuple(used)


def _advised(advisor, task, prompt, options):
    """Whether Automatic asks its text advisor: never for a removal, which has no words of the artist's, nor for an
    Expand with no description, nor where there is only one candidate."""
    return bool(advisor and task != "remove" and (task != "outpaint" or outpaint.described(prompt))
                and len(options) > 1)


def _whole_failed(name, model, why, advising):
    """What Automatic says when the one service it asked for a whole-picture edit failed: the advisor, before any
    picture was sent, or the service that makes the edit, in the words a model picked by hand gets."""
    from . import outcome

    if not advising:
        return outcome.cloud(name, model, why)
    return outcome.Said(f"{name} could not choose a service for this edit, so no picture was sent. Check its key, or "
                        "turn it off in Cloud services.", detail=f"{name} · {why}", actions=("cloud",))


def cost_words(cost):
    """What a finished request cost, as its provider said: " It cost $0.0042." or, with credits, " It cost $0.04
    (8 credits)."; "" when the provider did not say."""
    if not cost:
        return ""
    usd, credits = cost
    money = "nothing" if usd == 0 else f"${usd:.4f}" if usd < 0.01 else f"${usd:.2f}"
    if credits is None:
        return f" It cost {money}."
    count = f"{credits:g}"
    return f" It cost {money} ({count} credit{'' if count == '1' else 's'})."


class _Session:
    def __init__(self, service, revision, keys):
        self.service = service
        self.revision = revision
        self.keys = keys
        self.provider = ""
        self.cost = None  # (US dollars, credits or None) of the accepted result, when its provider said
        self.notes = []  # how the provider shaped the request, said before the closing words

    def check(self):
        if self.service.state.cancel_requested:
            raise GenerationCancelled("Cloud job cancelled.")
        if self.revision != self.service.cloud.revision:
            raise cloud_http.CloudError("Cloud settings changed.")

    def _client(self, provider, advice=False):
        self.check()
        self.provider = provider
        label = PROVIDERS[provider][0]
        with self.service.state.lock:
            self.service.state.model = label
            self.service.state.text = f"Choosing a method with {label}..." if advice else f"Rendering with {label}..."
        timeout = 20 if advice else cloud_http.TIMEOUTS.get(provider, 180)
        return cloud_http.Client(provider, self.check, timeout=timeout)

    def _kept(self, client):
        """Keep what the client learned about the request it made: its cost and the notes about its shape."""
        self.cost = getattr(client, "cost", None)
        self.notes = list(getattr(client, "notes", ()) or ())

    def attempt(self, task, prompt, size, *, local=None, image=None, mask=None, rectangular=True, references=()):
        """At most one advisor and one renderer. A failed paid call never triggers another paid route. Automatic
        sends no reference pictures (``_ready``). A failure returns None, for the artist's own computers to take over;
        a whole-picture edit ("instruct") has nothing there, so it ends with what went wrong."""
        svc = self.service
        advising = False
        if references:
            return None
        options, choice = cloud_route.options(self.keys, task, prompt, local=local, shape=size, rectangular=rectangular)
        if len(options) < cloud_route.least(task):
            return None
        advisor = next((name for name in cloud_advice.ADVISORS if name in self.keys), None)
        svc._check_document()
        svc._cloud_active = True
        try:
            self.check()
            # Removal has no artist prompt. Do not send a generic description for a paid opinion.
            if _advised(advisor, task, prompt, options):
                advising = True
                choice = cloud_advice.advise(
                    advisor, self.keys[advisor], task, prompt, options, choice, self._client(advisor, advice=True)
                )
                self.check()
                if choice not in options:
                    raise ValueError("Unavailable choice.")
                advising = False
                svc._notice(f"{PROVIDERS[advisor][0]} helped choose the method using text only.")
            if choice == cloud_route.LOCAL:
                return None
            if local and choice in local:
                return local[choice]
            svc._check_document()
            client = self._client(choice)
            name = PROVIDERS[choice][0]
            if choice == "openrouter" and task == "generate":
                result = cloud_advice.generate(self.keys[choice], prompt, size, client)
                result = ImageOps.fit(result, size, Image.Resampling.LANCZOS)
                model = cloud_advice.IMAGE_MODEL
            else:
                words = outpaint.instruction(prompt) if task == "outpaint" else prompt
                result = cloud_images.render(choice, self.keys[choice], task, words, size, image, mask, client)
                model = cloud_images.MODELS[choice, task]
            self._kept(client)
            self.check()
            if result.size != size or result.convert("RGBA").getchannel("A").getextrema()[1] == 0:
                raise ValueError("Invalid cloud image.")
            result.info.clear()
            return result, name, model
        except GenerationCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - remote errors must never expose keys, prompts, bodies or links
            if svc.state.cancel_requested:
                raise GenerationCancelled("Cloud job cancelled.") from None
            svc._check_document()
            label = PROVIDERS[self.provider][0] if self.provider else "Cloud"
            if task == "instruct":
                self.check()  # changed cloud settings say so themselves
                why = str(exc) if type(exc) is cloud_http.CloudError else type(exc).__name__
                raise _whole_failed(label, "" if advising else cloud_images.MODELS.get((choice, task), ""), why,
                                    advising) from None
            detail = f" {exc}" if type(exc) is cloud_http.CloudError else ""
            svc._notice(f"{label} unavailable.{detail} {_instead(svc)}")
            return None
        finally:
            svc._cloud_active = False
            with svc.state.lock:
                svc.state.model = ""
                svc.state.text = "Choosing a method..."

    def accept(self, name, model):
        self.check()
        self.service._check_document()
        self._done(f"Automatic used {name} ({model}), a paid service.{cost_words(self.cost)}")

    def _done(self, text):
        for note in self.notes:
            self.service._notice(note)
        # The same words end the job, so Generate, which has no results card, can show them afterwards.
        self.service._notice(text)
        with self.service.state.lock:
            self.service.state.text = text


class _ManualSession(_Session):
    """A named model is the entire route. A failed request may already have cost money."""

    def __init__(self, service, revision, keys, model):
        super().__init__(service, revision, keys)
        self.model = model

    def attempt(self, task, prompt, size, *, local=None, image=None, mask=None, rectangular=True, references=()):
        from . import cloud_catalog, cloud_models

        svc = self.service
        self.check()
        references = tuple(references or ())
        row = svc.cloud.manual(self.model, task, pictures=task != "generate" or bool(references))
        provider = row["provider"]
        if row["id"] != self.model or task not in row["tasks"] or provider not in self.keys:
            raise ValueError("Check the selected cloud model, provider and key in Manage models.")
        limit = (row.get("references") or {}).get(task, 0)
        if len(references) > limit:
            raise ValueError(cloud_models.references_words(limit))
        if provider != "openrouter" and max(size) > 3 * min(size):
            raise ValueError("This cloud model supports aspect ratios up to 3:1.")
        if provider in ("magnific", "runware") and task == "outpaint" and not rectangular:
            raise ValueError(f"Choose rectangular expansion margins for {PROVIDERS[provider][0]}.")
        name, model = PROVIDERS[provider][0], row["name"]
        svc._check_document()
        client = self._client(provider)
        why = ""
        try:
            words = outpaint.instruction(prompt) if task == "outpaint" else prompt
            extra = {"references": references} if references else {}
            result = cloud_catalog.render(row, self.keys[provider], task, words, size, image, mask, client, **extra)
            self._kept(client)
            if result.size != size or result.convert("RGBA").getchannel("A").getextrema()[1] == 0:
                raise ValueError("Invalid cloud image.")
            result.info.clear()
        except GenerationCancelled:
            raise GenerationCancelled("Cloud job cancelled.") from None
        except Exception as exc:  # noqa: BLE001 - never include provider replies, signed links or keys in job logs
            result = None
            # A CloudError's text holds no reply, key or link by construction; of anything else only its type.
            why = str(exc) if type(exc) is cloud_http.CloudError else type(exc).__name__
        finally:
            with svc.state.lock:
                svc.state.model = ""
        self.check()
        svc._check_document()
        if result is None:
            from . import outcome

            raise outcome.cloud(name, model, why)
        return result, name, model

    def accept(self, name, model):
        self.check()
        self.service._check_document()
        self._done(f"Used {name} ({model}), a paid service.{cost_words(self.cost)}")


def generation(svc, app, image, p, seed, variations):
    """Return (completed, local model). A text-only request never exports visible document pixels; reference
    pictures go only to a model picked by hand, with the switch that allows sending pictures."""
    references = tuple(p.get("_reference_images") or ())
    session = _ready(svc, p, seed, variations, images=bool(references))
    if session is None:
        return False, generate.AUTO
    bridge = svc.bridge
    selection = None
    manual = isinstance(session, _ManualSession)
    if image is None:
        if manual and "ratio" in p:
            from . import generate_size

            plan = generate_size.resolve(app, session.model, p["ratio"], p["megapixels"])
            p.update(width=plan["width"], height=plan["height"])
        size = int(p.get("width", 0)), int(p.get("height", 0))
        if min(size) <= 0:
            size = GENERATE_SIZE
    else:
        app._check_image(image)
        selection = bridge.selection_rect(image)
        origin = selection or bridge.image_rect(image)
        size = origin.width, origin.height
        if selection is not None and not bridge.capture_selection(image):
            raise RuntimeError("Selection changed before generation.")
    if not _shape_ok(size):
        if manual:
            raise ValueError("Cloud jobs support up to 20 MP and 8192 pixels per side.")
        return False, generate.AUTO
    local = {}
    if not manual and any(provider in session.keys for provider in cloud_advice.ADVISORS):
        try:
            shown = [e.id for e in app.installed_models(generate.CAPABILITY)
                     if model_visible(app.settings, e.id, generate.KIND)]
            local = cloud_route.local_models(shown)
        except Exception:  # noqa: BLE001 - inventory may be temporarily unavailable
            local = {}
    decision = session.attempt("generate", str(p["prompt"]), size, local=local,
                               **({"references": references} if references else {}))
    if decision is None or isinstance(decision, str):
        return False, decision or generate.AUTO
    result, name, model = decision
    session.accept(name, model)
    buffer = io.BytesIO()
    result.save(buffer, "PNG")
    files = [buffer.getvalue()]
    title = f"Generate ({name} · {model})" if manual else f"Generate ({name})"
    # After this boundary never retry a failed document operation through another engine.
    if image is None:
        bridge.new_image_from_pngs(files, title, app.paths.temp, size=size)
    else:
        bridge.insert_results(
            image,
            files,
            origin,
            title,
            0.0,
            app.paths.temp,
            use_selection_mask=selection is not None,
            scale_to_origin=True,
        )
    return True, generate.AUTO


def _bad_expansion(result, source, found):
    if outpaint.left_empty(result, found):
        return True
    # A model may substitute flat gray even if the input band was white. Compare to the retained edge.
    left, top, right, bottom = found.kept
    for band in found.bands:
        x, y, end_x, end_y = band.box
        neighbor = {
            "left": (left, top, min(right, left + band.depth), bottom),
            "right": (max(left, right - band.depth), top, right, bottom),
            "top": (left, top, right, min(bottom, top + band.depth)),
            "bottom": (left, max(top, bottom - band.depth), right, bottom),
        }[band.side]
        pad = min(8, (min(end_x - x, end_y - y) - 1) // 4)
        interior = result.crop((x + pad, y + pad, end_x - pad, end_y - pad))
        if (
            max(ImageStat.Stat(interior.convert("RGB")).stddev) < 3
            and max(ImageStat.Stat(source.crop(neighbor).convert("RGB")).stddev) > 14
        ):
            return True
    return False


def _instead(svc):
    """Where Automatic went on after a paid service was no help."""
    from . import outcome  # it reads this module's words too

    return f"Automatic used the AI on {outcome.computer_name(getattr(svc, '_job_app', None))} instead."


def fill(svc, app, image, p, seed, variations, *, removing=False, frame=None):
    """Preserve the exact edit or widened removal mask. Only Automatic permits local fallback. A whole-picture edit
    (``wholePicture``) sends the picture and the words, no selection, and its result covers the whole picture; with
    Automatic it goes only to a provider that makes one, and there is no local fallback (``NO_WHOLE``)."""
    whole = p.get("wholePicture") is True and not removing and frame is None
    references = tuple(p.get("_reference_images") or ()) if not removing else ()
    session = _ready(svc, p, seed, variations, images=True)
    if session is None:
        if whole:
            raise RuntimeError(NO_WHOLE)
        return None
    manual = isinstance(session, _ManualSession)
    source, mask = frame if frame is not None else svc.bridge._snapshot(image)
    if whole and source is not None:
        mask = Image.new("L", source.size, 255)  # the result covers the whole picture, as the layer's mask says
    if mask is None or not mask.getbbox() or not _shape_ok(source.size) or mask.size != source.size:
        if manual:
            raise ValueError("Check the selection and canvas size. Cloud jobs support up to 20 MP and 8192 pixels per side.")
        return None
    area = sum(level * n for level, n in enumerate(mask.histogram())) / (255 * source.width * source.height)
    prompt = _REMOVE if removing else str(p.get("prompt", "")).strip()
    if not prompt:
        if manual or whole:
            raise ValueError("Describe what you want to change.")
        return None
    found = None if removing or whole else outpaint.find(source, mask)
    if frame is not None and not found:
        raise ValueError("Could not locate the empty margins. Try extending a larger area.")
    rectangular = False
    if removing:
        if not manual and not _REMOVAL[0] <= area < _REMOVAL[1]:
            return None
        task = "remove"
    elif whole:
        task = "instruct"
    elif found:
        if found.spare or not found.bands:
            if manual:
                raise ValueError("Select just the empty margins to extend your picture.")
            return None
        requested = Image.new("L", source.size)
        for band in found.bands:
            requested.paste(255, band.box)
        full = Image.new("L", source.size, 255)
        full.paste(0, found.kept)
        rectangular = ImageChops.difference(full, requested).getbbox() is None
        mask = requested
        task = "outpaint"
    else:
        # The measured local recolor and exact text paths must retain their edge quality and quick preview.
        if not manual and (area < _LEAST_EDIT or recolor._instructions(prompt) or local_text.request(prompt)):
            return None
        task = "edit"
    app._check_image(image)
    extra = {"references": references} if references and task in ("edit", "instruct") else {}
    if references and not extra and manual:
        raise ValueError("This model takes no reference pictures for this operation. Remove them or change models.")
    choice = session.attempt(task, prompt, source.size, image=source, mask=None if whole else mask,
                             rectangular=rectangular, **extra)
    if choice is None:
        if whole:
            raise RuntimeError(NO_WHOLE)
        return None
    result, name, model = choice
    left, top, right, bottom = box = mask.getbbox()
    pixels = result.crop(box).convert("RGBA")
    change = ImageChops.difference(pixels.convert("RGB"), source.crop(box).convert("RGB")).convert("L")
    if not ImageChops.multiply(change, mask.crop(box)).getbbox() or (found and _bad_expansion(result, source, found)):
        if whole:
            raise RuntimeError(f"{name} returned the picture unchanged. No other model was run.")
        if manual:
            raise RuntimeError(f"{name} left the selected area unfilled. No other model was run.")
        svc._notice(f"{name}, a paid service, did not fill the marked area, so its result is not shown. {_instead(svc)}")
        return None
    # The results card's title: who made it and that it was paid.
    label = f"{name} · {model} · paid" if manual else f"Made by {name} · paid"
    layer = PCLayer(
        None,
        f"{'Edit' if task == 'instruct' else task.capitalize()} ({name})",
        Rect(left, top, right - left, bottom - top),
        pixels.tobytes(),
        mask_kind="pixels",
        mask=mask.crop(box).tobytes(),
        label=label,
    )
    if removing:
        from .removal_check import RemovalChecks

        checks = RemovalChecks(source, mask)
        if checks.object_remains(layer) or checks.guide_left(layer):
            if not manual:
                svc._notice(f"{name}, a paid service, left part of it in the photo, so its result is not shown. {_instead(svc)}")
                return None
            getattr(svc, "_noted", lambda text, _level: svc._notice(text))(REMAINS, "warn")
        svc._removal_share = round(area, 5)
    else:
        svc._edit_share = round(area, 5)
    session.accept(name, model)
    image.layers.append(layer)
    image.pending, image.pending_group = [layer], ""
    return [layer]
