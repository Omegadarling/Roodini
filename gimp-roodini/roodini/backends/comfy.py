# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""ComfyUI backend: builds graphs, uploads inputs, streams progress and previews."""

from __future__ import annotations

import hashlib
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .. import engine_files, hardware, job_inputs, png, workflow
from ..backend import (
    Backend,
    BackendUnavailable,
    CancelCallback,
    GenerationCancelled,
    GenerationResult,
    GenerationTimeout,
    HealthStatus,
    InpaintRequest,
    ModelMissing,
    ModelSpec,
    OutOfMemory,
    PreviewCallback,
    Progress,
    ProgressCallback,
    Txt2ImgRequest,
    UnsupportedGpu,
    WorkflowRejected,
    validate_edit_references,
)
from ..comfy_api import CANCEL_TIMEOUT_S, ComfyApiError, ComfyClient, ComfyExecutionError, prompt_interrupt_supported
from ..geometry import estimate_timeout, seed_or_random

# While the server keeps sending progress, previews or node events, the
# deadline moves to at least this many seconds after the last one: the
# estimate only has to cover a silent stretch, not the whole job.
ACTIVITY_EXTENSION = 180.0
# FLUX and Qwen on a partly offloaded 8 GB card ran 87 to 151 s warm (median
# 112 s); the old 134 to 166 s estimate cut 3 of 31 FLUX runs. Minimum timeout
# for these families (any progress message still extends the deadline).
SLOW_ARCHS = ("flux", "qwen_image", "fibo2", "h3_image", "moss_image", "ideogram46")
SLOW_MODEL_FLOOR = 240.0
# Model folders searched for the size of a request's model files.
MODEL_FOLDERS = ("checkpoints", "diffusion_models", "unet", "clip", "text_encoders", "vae", "inpaint")

CONNECTION_LOST = (
    "ComfyUI stopped while it was generating (it crashed or was closed), so the image was not changed. "
    "Run the command again to restart it; if this keeps happening, read comfyui.log in the roodini "
    "folder of your GIMP profile."
)


class ComfyBackend(Backend):
    name = "comfyui"

    def __init__(
        self,
        url: str = "http://127.0.0.1:8188",
        client: ComfyClient | None = None,
        request_timeout: float = 0.0,
        logger=None,
        models_root: Path | str | None = None,
        *,
        shared_queue: bool = False,
    ) -> None:
        self.url = url
        self.models_root = Path(models_root) if models_root else None
        self.shared_queue = shared_queue
        self.client = client or ComfyClient(url)
        self.request_timeout = request_timeout  # 0 = estimate per request
        self.log = logger
        self._caps: workflow.Capabilities | None = None
        self._progress = Progress()
        self._first_step = 0.0  # monotonic time of the first sampling step of the current job
        self._prompt_id: str | None = None
        self._see_through: list[bytes] = []  # of the current job's results (``workflow.SEE_THROUGH_NODE``)

    # ------------------------------------------------------------------

    def capabilities(self, refresh: bool = False) -> workflow.Capabilities:
        if self._caps is None or refresh:
            info = self.client.object_info("INPAINT_ExpandMask")
            # Send the native LaMa node by the id this engine advertises: the new one, else the one of a pack copied
            # before the rename (an engine elsewhere may not have the new pack yet). Neither: the plain LaMa path.
            node = ""
            for candidate in (workflow.NATIVE_LAMA_NODE, *workflow.LEGACY_NATIVE_LAMA_NODES):
                if self.client.object_info(candidate):
                    node = candidate
                    break
            self._caps = workflow.Capabilities(inpaint_nodes=bool(info), native_lama=bool(node),
                                               native_lama_node=node or workflow.NATIVE_LAMA_NODE,
                                               lama_megapixels=workflow.lama_limit(self._card_memory()) if node else 0.0)
        return self._caps

    def _card_memory(self) -> int:
        """The memory of the graphics card this engine computes on, 0 for a processor and where it does not say."""
        try:
            device = (self.client.system_stats().get("devices") or [{}])[0]
            return int(device.get("vram_total") or 0) if str(device.get("type", "")).lower() == "cuda" else 0
        except Exception:  # noqa: BLE001 - then the node's own reckoning counts, as before
            return 0

    def health(self) -> HealthStatus:
        try:
            stats = self.client.system_stats()
        except ComfyApiError as err:
            return HealthStatus(False, str(err))
        devices = stats.get("devices") or [{}]
        version = str(stats.get("system", {}).get("comfyui_version", ""))
        try:
            checkpoints = self.client.combo_options("CheckpointLoaderSimple", "ckpt_name")
            caps = self.capabilities(refresh=True)
            heads = self.client.combo_options("INPAINT_LoadFooocusInpaint", "head") if caps.inpaint_nodes else []
            patches = self.client.combo_options("INPAINT_LoadFooocusInpaint", "patch") if caps.inpaint_nodes else []
        except ComfyApiError as err:
            return HealthStatus(False, f"server answered but node info failed: {err}", version)
        device_kind, device = hardware.backend_device(stats)
        return HealthStatus(
            True,
            f"ComfyUI {version}",
            version,
            checkpoints,
            caps.inpaint_nodes,
            heads,
            patches,
            int(devices[0].get("vram_total", 0)),
            int(devices[0].get("vram_free", 0)),
            device,
            device_kind,
        )

    def progress(self) -> Progress:
        return self._progress

    def cancel(self, *, stop_running: bool = False) -> None:
        """Cancel our prompt. Without ``stop_running`` it follows the queue's owner (``cancel_generation``): only our
        pending prompt on a shared server, the running job and the queue on a server Roodini manages.
        ``stop_running`` (the companion's Cancel) deletes our queued prompt and also stops it if it is the one running,
        where the server can stop one prompt by its id, and gives each request ``CANCEL_TIMEOUT_S``. Never another
        job: no bare interrupt, no queue clear."""
        if not stop_running:
            self.client.cancel_generation(self._prompt_id, shared_queue=self.shared_queue)
            return
        if not self._prompt_id:
            return
        prompt_id = self._prompt_id
        try:
            self.client.cancel_prompt(prompt_id, timeout=CANCEL_TIMEOUT_S)
        except ComfyApiError:
            pass
        try:
            if prompt_interrupt_supported(self.client, lookup=True):
                self.client.interrupt_prompt(prompt_id, timeout=CANCEL_TIMEOUT_S)
        except ComfyApiError:
            pass

    # ------------------------------------------------------------------

    def inpaint(
        self,
        request: InpaintRequest,
        progress: ProgressCallback | None = None,
        preview: PreviewCallback | None = None,
        cancel: CancelCallback | None = None,
    ) -> GenerationResult:
        references = request.reference_images
        if references:
            try:
                if request.mode != "fill" or not request.prompt.strip():
                    raise ValueError("Reference images require a prompted edit.")
                validate_edit_references(request.model.effective_template, len(references))
                _check_reference_pngs(references, start=2)
            except ValueError as err:
                raise WorkflowRejected(str(err)) from err
        caps = self.capabilities()
        if request.model.uses_fooocus and not caps.inpaint_nodes:
            raise ModelMissing("the Fooocus inpaint patch needs comfyui-inpaint-nodes on the server")
        seed = seed_or_random(request.sampling.seed)
        self._report(progress, 0.0, "Uploading selection and references..." if references else "Uploading selection...")
        started = time.monotonic()
        try:
            image_data = workflow.probe_safe_png(request.image_png)
            mask_data = workflow.probe_safe_png(request.mask_png)
            # Named after the content: the same crop and mask (a re-run with another seed or prompt)
            # get the same file names, now in ComfyUI's temp folder, so ComfyUI reuses its cached outputs
            # of the nodes that only depend on them (image and mask preparation, VAE encode) instead of
            # running them again.
            job = _content_id(image_data, mask_data)
            with self._until_cancelled(cancel):
                image_ref = job_inputs.upload(self.client, f"sb-{job}-image.png", image_data)
                mask_ref = job_inputs.upload(self.client, f"sb-{job}-mask.png", mask_data)
                reference_refs = _upload_references(self.client, references, cancel)
        except ComfyApiError as err:
            raise BackendUnavailable(f"upload failed: {err}") from err
        if references:
            if cancel and cancel():
                raise GenerationCancelled("cancelled before submitting the edit")
            # The target and mask keep their cache IDs across attachment changes.
            job = _content_id(image_data, mask_data, *references)
        if self.log:
            self.log.info(
                "timing: upload image=%d mask=%d bytes in %.3f s",
                len(image_data),
                len(mask_data),
                time.monotonic() - started,
            )
        prefix = f"{engine_files.OWN}/{request.mode}-{job}"
        try:
            graph = workflow.build_fill(
                request, image_ref, mask_ref, seed, caps, filename_prefix=prefix, reference_refs=tuple(reference_refs)
            )
            graph = self._keep_here(graph, prefix)
        except ValueError as err:
            raise WorkflowRejected(str(err)) from err
        pixels = int(getattr(request, "work_pixels", 0) or request.work_width * request.work_height)
        fallback = False
        try:
            images = self._run(
                graph, request.sampling.steps, request.sampling.batch, pixels, progress, preview, cancel, request.model
            )
        except WorkflowRejected as err:
            # The telea / navier-stokes pre-fill modes need OpenCV on the server.
            # Fall back to the dependency-free neutral fill instead of failing.
            if "cv2" not in str(err) or request.prefill_mode == "neutral":
                raise
            if self.log:
                self.log.warning("server has no OpenCV; retrying with neutral pre-fill")
            request.prefill_mode = "neutral"
            fallback = True
            graph = workflow.build_fill(
                request, image_ref, mask_ref, seed, caps, filename_prefix=prefix, reference_refs=tuple(reference_refs)
            )
            graph = self._keep_here(graph, prefix)
            images = self._run(
                graph, request.sampling.steps, request.sampling.batch, pixels, progress, preview, cancel, request.model
            )
        info = {"job": job, "graph": graph, "backend": self.name}
        if fallback:
            info["prefill_fallback"] = "no-opencv"
        if self._see_through:
            info["see_through"] = self._see_through
        if caps.native_lama and caps.lama_megapixels:
            info["lama_megapixels"] = caps.lama_megapixels
        return GenerationResult(images, seed, info)

    def txt2img(
        self,
        request: Txt2ImgRequest,
        progress: ProgressCallback | None = None,
        preview: PreviewCallback | None = None,
        cancel: CancelCallback | None = None,
    ) -> GenerationResult:
        seed = seed_or_random(request.sampling.seed)
        job = uuid.uuid4().hex[:12]
        try:
            references = request.reference_images
            if references:
                if not request.prompt.strip():
                    raise ValueError("Describe the picture first.")
                workflow.validate_generate_references(request.model, len(references))
                _check_reference_pngs(references, start=1)
                self._report(progress, 0.0, "Uploading reference images...")
            with self._until_cancelled(cancel):
                refs = _upload_references(self.client, references, cancel)
                begin = _upload_references(self.client, (request.begin,), cancel) if request.begin else ()
            if refs and cancel and cancel():
                raise GenerationCancelled("cancelled before submitting Generate")
            prefix = f"{engine_files.OWN}/txt2img-{job}"
            graph = self._keep_here(
                workflow.build_txt2img(
                    request, seed, filename_prefix=prefix, reference_refs=refs, **({"begin_ref": begin[0]} if begin else {})
                ),
                prefix,
            )
        except ComfyApiError as err:
            raise BackendUnavailable(f"upload failed: {err}") from err
        except ValueError as err:
            raise WorkflowRejected(str(err)) from err
        images = self._run(
            graph,
            request.sampling.steps,
            request.sampling.batch,
            request.width * request.height,
            progress,
            preview,
            cancel,
            request.model,
        )
        return GenerationResult(images, seed, {"job": job, "graph": graph, "backend": self.name})

    # ------------------------------------------------------------------

    @contextmanager
    def _until_cancelled(self, cancel: CancelCallback | None):
        """A Cancel also ends the client's rests before it tries a closed connection once more (``ComfyClient.given_up``)."""
        self.client.given_up = cancel
        try:
            yield
        except ComfyApiError as err:
            if cancel and cancel() and not err.status:
                raise GenerationCancelled(str(err)) from err
            raise
        finally:
            self.client.given_up = None

    def _run(
        self,
        graph: dict,
        steps: int,
        batch: int,
        pixels: int,
        progress: ProgressCallback | None,
        preview: PreviewCallback | None = None,
        cancel: CancelCallback | None = None,
        model: ModelSpec | None = None,
    ) -> list[bytes]:
        timeout = self.request_timeout or self._estimate(steps, batch, pixels, model)
        started = time.monotonic()
        self._first_step = 0.0
        replayed = False
        while True:
            entry, queued = self._queue_and_wait(graph, steps, batch, timeout, started, progress, preview, cancel,
                                                 model)
            finished = time.monotonic()
            self._report(progress, 0.99, "Downloading result...")
            try:
                with self._until_cancelled(cancel):
                    images = self.client.output_images(entry, workflow.OUTPUT_NODE)
                break
            except ComfyApiError as err:
                # Not found: ComfyUI handed back its cached result of the same graph (the same edit with a fixed seed),
                # whose file the clean-up of an earlier job deleted. Clear its cache and run the graph once more.
                if err.status == 404 and not replayed and self._clear_cache(progress, stale=True):
                    replayed = True
                    continue
                if self._connection_lost(err):
                    raise BackendUnavailable(CONNECTION_LOST) from err
                raise BackendUnavailable(f"could not download the result: {err}") from err
        if self.log:
            first = self._first_step or finished
            self.log.info(
                "timing: queue->first step %.3f s, sampling %.3f s, download %d bytes in %.3f s",
                first - queued,
                finished - first,
                sum(len(i) for i in images),
                time.monotonic() - finished,
            )
        if not images:
            raise WorkflowRejected("the workflow finished without producing an image")
        self._see_through = self._parts_shown(graph, entry, len(images))
        return images

    def _parts_shown(self, graph: dict, entry: dict, results: int) -> list[bytes]:
        """The small pictures of where each result shows the photo instead of what the model drew, [] where the graph
        makes none or they cannot be had: then nobody is told, and the results are there all the same."""
        if workflow.SEE_THROUGH_NODE not in graph:
            return []
        try:
            parts = self.client.output_images(entry, workflow.SEE_THROUGH_NODE)
        except ComfyApiError as err:
            if self.log:
                self.log.info("the see-through parts could not be downloaded: %s", err)
            return []
        return parts if len(parts) == results else []

    def _queue_and_wait(self, graph, steps, batch, timeout, started, progress, preview, cancel, model):
        """Queue ``graph`` and wait for its history entry: (entry, when it was queued). A loader out of address space
        clears the server's cache and queues it once more (``_clear_cache``)."""
        for attempt in (1, 2):
            deadline = time.monotonic() + timeout
            self._report(progress, 0.02, "Submitting workflow...")
            try:
                with self._until_cancelled(cancel):
                    prompt_id = self.client.queue_prompt(graph)
                self._prompt_id = prompt_id
            except ComfyApiError as err:
                raise self._translate_queue_error(err, graph) from err
            self._progress = Progress(0.0, "queued", True)
            queued = time.monotonic()
            if self.log:
                self.log.info("queued prompt %s (timeout %.0fs, %d steps x %d)", prompt_id, timeout, steps, batch)
            try:
                entry = self.client.wait_for(
                    prompt_id,
                    workflow.total_steps(graph),
                    deadline,
                    self._wrap(progress),
                    preview=preview,
                    cancel=cancel,
                    activity_extension=0.0 if self.request_timeout else ACTIVITY_EXTENSION,
                    wait_for_queue=bool(model and model.effective_template in workflow.SERVER_TEMPLATES),
                    shared_queue=self.shared_queue,
                )
                break
            except ComfyExecutionError as err:
                if attempt == 1 and err.is_loader_exhausted and self._clear_cache(progress):
                    continue  # the same workflow once more, now that the server can load pictures again
                if err.is_unsupported_gpu:
                    raise UnsupportedGpu(str(err)) from err
                if err.is_out_of_memory:
                    raise OutOfMemory(str(err)) from err
                raise WorkflowRejected(f"{err.node_type or 'node'}: {err}") from err
            except ComfyApiError as err:
                text = str(err)
                if "cancelled" in text or "interrupted" in text:
                    raise GenerationCancelled(text) from err
                if "timed out" in text:
                    self.cancel()
                    raise GenerationTimeout(f"no result after {time.monotonic() - started:.0f} s") from err
                if self._connection_lost(err):
                    raise BackendUnavailable(CONNECTION_LOST) from err
                raise BackendUnavailable(text) from err
            finally:
                self._progress = Progress(1.0, "done", False)
        return entry, queued

    def _keep_here(self, graph: dict, prefix: str) -> dict:
        """A job of the companion on an engine on this computer saves its results in ComfyUI's output/roodini, where
        the job's clean-up deletes them (engine_files). Elsewhere they stay previews in ComfyUI's temp folder."""
        here = engine_files.here(getattr(self.client, "base_url", None))
        return workflow.saved_results(graph, prefix) if here else graph

    def _clear_cache(self, progress: ProgressCallback | None, stale: bool = False) -> bool:
        """Clear the server's cache, which keeps its models loaded: after its image loader ran out of address space
        (``is_loader_exhausted``), or (``stale``) when it handed back a cached result whose file is gone. True when
        the workflow is worth one more try."""
        self._report(progress, 0.02, "Clearing the engine's picture cache...")
        try:
            self.client.clear_cache()
        except ComfyApiError:
            return False
        if self.log:
            self.log.info("the server's cached result had no file left: cache cleared, running once more" if stale
                          else "the server's image loader had no address space left: cache cleared, trying once more")
        return True

    def _estimate(self, steps: int, batch: int, pixels: int, model: ModelSpec | None) -> float:
        """Automatic timeout: sampling time plus the load time of the model
        files, with the cold floor when the server's last prompt used other
        model files (or there was none, e.g. right after a start)."""
        names = model_files(model)
        cold = False
        if names:
            try:
                cold = not names <= self.client.last_model_files()
            except (ComfyApiError, AttributeError, TypeError, ValueError):
                cold = True  # unknown: allow for a load
        size = model_bytes(self.models_root, names)
        floor = SLOW_MODEL_FLOOR if model is not None and model.arch in SLOW_ARCHS else 120.0
        timeout = estimate_timeout(steps, batch, pixels, floor=floor, model_bytes=size, cold=cold)
        if self.log:
            self.log.info(
                "timeout estimate %.0f s (model files %.1f GB, %s)", timeout, size / 1e9, "cold" if cold else "warm"
            )
        return timeout

    def _connection_lost(self, err: ComfyApiError) -> bool:
        """A transport failure (no HTTP status) while ComfyUI no longer answers: it stopped mid-job."""
        return not err.status and not self.client.is_alive(timeout=2.0)

    def _wrap(self, progress: ProgressCallback | None) -> ProgressCallback:
        def cb(fraction: float, text: str) -> None:
            if not self._first_step and "step" in text:
                self._first_step = time.monotonic()  # for the timing log line
            self._progress = Progress(fraction, text, fraction < 1.0)
            if progress:
                progress(fraction, text)

        return cb

    @staticmethod
    def _report(progress: ProgressCallback | None, fraction: float, text: str) -> None:
        if progress:
            progress(fraction, text)

    @staticmethod
    def _translate_queue_error(err: ComfyApiError, graph: dict) -> Exception:
        if err.node_errors:
            text = workflow.describe_node_errors(err.node_errors, graph)
            lowered = text.lower()
            if "not in list" in lowered or (
                "invalid" in lowered and ("ckpt" in lowered or "patch" in lowered or "head" in lowered)
            ):
                return ModelMissing(text)
            return WorkflowRejected(text)
        if err.status == 0:
            return BackendUnavailable(str(err))
        return WorkflowRejected(str(err))


def _check_reference_pngs(references: tuple[bytes, ...], *, start: int) -> None:
    """Check the whole list before uploading anything. Edit reserves slot 1 for its target."""
    for index, data in enumerate(references, start=start):
        if not isinstance(data, bytes):
            raise ValueError(f"Image {index} is not an encoded PNG.")
        try:
            width, height, _depth, _color = png.read_header(data)
        except png.PngError as err:
            raise ValueError(f"Image {index} is not an encoded PNG.") from err
        if min(width, height) < 1:
            raise ValueError(f"Image {index} has invalid dimensions.")


def _upload_references(client, references: tuple[bytes, ...], cancel) -> tuple[str, ...]:
    refs = []
    for data in references:
        if cancel and cancel():
            raise GenerationCancelled("cancelled before uploading reference images")
        data = workflow.probe_safe_png(data)
        refs.append(job_inputs.upload(client, f"sb-{_content_id(data)}-reference.png", data))
    return tuple(refs)


def _content_id(*parts: bytes) -> str:
    """12 hex digits identifying ``parts`` (used in upload and output file names)."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()[:12]


def model_files(model: ModelSpec | None) -> set[str]:
    """File names a request loads (checkpoint, UNet, text encoders, VAE,
    removal model, Fooocus files)."""
    if model is None:
        return set()
    names = (
        model.checkpoint,
        model.unet,
        model.clip1,
        model.clip2,
        model.vae,
        model.inpaint_model,
        model.fooocus_head if model.uses_fooocus else "",
        model.fooocus_patch if model.uses_fooocus else "",
    )
    return {n for n in names if n}


def model_bytes(models_root: Path | None, names: set[str]) -> int:
    """Total size on disk of ``names`` under the usual model folders of
    ``models_root`` (0 for files not found, or without a root)."""
    if models_root is None:
        return 0
    total = 0
    for name in names:
        for folder in MODEL_FOLDERS:
            path = models_root / folder / name
            try:
                if path.is_file():
                    total += path.stat().st_size
                    break
            except OSError:
                continue
    return total
