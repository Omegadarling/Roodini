# SPDX-License-Identifier: Apache-2.0
"""Bounded HTTPS transport. A renderer's key stays on that renderer's API host."""

from __future__ import annotations

import base64
import io
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from PIL import Image

HOSTS = {
    "fal": "fal.run",
    "openai": "api.openai.com",
    "anthropic": "api.anthropic.com",
    "openrouter": "openrouter.ai",
    "magnific": "api.magnific.com",
    "runware": "api.runware.ai",
    "bananaapi": "api.bananaapi.io",
}
# Where a provider's finished picture may be fetched from, without a key. Banana API's resultImageUrl is on
# tempfile.aiquickdraw.com (live check, 2026-12-20); its own domain stays allowed in case it moves results there.
RESULT_HOSTS = {"bananaapi": ("tempfile.aiquickdraw.com", "bananaapi.io")}
# The longest one paid request, its polls and its download may take, in seconds. Banana API works in the background.
# Runware, Magnific and fal draw their newest models (GPT Image 2.6, Nano Banana 3, Magnific One at 2K) for longer.
TIMEOUTS = {"bananaapi": 300, "runware": 300, "magnific": 300, "fal": 300}
# Runware's error codes that may appear in a CloudError's text: names, never a reply's own words.
RUNWARE_CODES = frozenset((
    "invalidApiKey", "insufficientCredits", "rejectedContent", "rejectedRequest", "serviceOverloaded",
    "inferenceRateLimitExceeded", "failedGeneration", "unavailableProvider", "timedOutTask",
))
# Every request names the app. Banana API's front end (Cloudflare) refuses Python's own name with HTTP 403 and
# "error code: 1010" before the API sees the request, whatever the key (live check, 2026-12-20).
USER_AGENT = "Roodini"
MAX_FILE = 32 * 1024 * 1024
MAX_JSON = 48 * 1024 * 1024
MAX_PIXELS = 32 * 1024 * 1024


class CloudError(Exception):
    """Messages contain no remote response, credentials or signed links. ``code``: a provider's error name from an
    allow-list (``RUNWARE_CODES``); ``retry_after``: the seconds it asked to wait, when it said."""

    def __init__(self, message="", *, code="", retry_after=None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def error_code(body):
    """(code, retry_after) from a Runware-shaped error body, ``{"errors": [{"code", "retryAfter"}]}``. Only a code in
    the allow-list is kept, so no other text of the reply can reach a message."""
    try:
        data = json.loads(body) if isinstance(body, (bytes, str)) else body
        first = data["errors"][0]
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        return "", None
    if not isinstance(first, dict):
        return "", None
    code = first.get("code") if first.get("code") in RUNWARE_CODES else ""
    wait = first.get("retryAfter")
    if type(wait) not in (int, float) or not 0 <= wait <= 3600:
        wait = None
    return code, wait


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _host(url):
    if not isinstance(url, str) or len(url) > 16384 or "\\" in url or any(c.isspace() for c in url):
        raise CloudError("Invalid cloud address.")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or parsed.fragment
    ):
        raise CloudError("Invalid cloud address.")
    return parsed.hostname


class Client:
    def __init__(self, provider, check, *, timeout=150):
        self.host = HOSTS[provider]
        self.check = check
        self.deadline = time.monotonic() + timeout
        self.opener = urllib.request.build_opener(_NoRedirects())
        # What the last request cost, in US dollars (and credits, for a provider that counts them), when the provider
        # says; and plain sentences about how the request was shaped (a size rounded, a ratio chosen) for the notices.
        self.cost = None
        self.notes = []

    def _remaining(self):
        self.check()
        seconds = self.deadline - time.monotonic()
        if seconds <= 0:
            raise CloudError("Cloud request timed out.")
        return seconds

    def pause(self, seconds):
        stop = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < stop:
            self._remaining()
            time.sleep(min(0.15, max(0.0, stop - time.monotonic())))

    def _read(self, url, *, headers=None, body=None, downloads=None):
        host = _host(url)
        if downloads is None:
            if host != self.host:
                raise CloudError("Unexpected provider host.")
        elif headers or body or not any(host == item or host.endswith("." + item) for item in downloads if item):
            raise CloudError("Unexpected result host.")
        cap = MAX_JSON if downloads is None else MAX_FILE
        if body is not None and len(body) > MAX_JSON:
            raise CloudError("Input exceeds the cloud size limit.")
        request = urllib.request.Request(url, data=body, headers={**(headers or {}), "User-Agent": USER_AGENT})
        # A socket can block until the provider finishes rendering. Release the editor on
        # Cancel, without starting another request or handing a late response to a later job.
        timeout = self._remaining()
        stop = threading.Event()
        ready = threading.Event()
        result = []

        def receive():
            try:
                if not stop.is_set():
                    result.append(self._receive(request, cap, timeout, stop))
            except Exception as exc:  # noqa: BLE001 - re-raise on the job thread
                result.append(exc)
            finally:
                ready.set()

        threading.Thread(target=receive, name="roodini-cloud-response", daemon=True).start()
        try:
            while not ready.wait(0.15):
                self._remaining()
            self._remaining()
            if not result:
                raise CloudError("Cloud connection ended.")
            if isinstance(result[0], Exception):
                raise result[0]
            return result[0]
        finally:
            stop.set()

    def _receive(self, request, cap, timeout, stop):
        try:
            with self.opener.open(request, timeout=timeout) as response:
                output = bytearray()
                while True:
                    if stop.is_set() or time.monotonic() >= self.deadline:
                        raise CloudError("Cloud request timed out.")
                    part = response.read(65536)
                    if not part:
                        return bytes(output)
                    if len(output) + len(part) > cap:
                        raise CloudError("Response exceeds the cloud size limit.")
                    output.extend(part)
        except urllib.error.HTTPError as exc:
            try:
                code, wait = error_code(exc.read(65536))
            except (OSError, ValueError, AttributeError):
                code, wait = "", None
            finally:
                exc.close()
            named = f" ({code})" if code else ""
            raise CloudError(f"Provider returned HTTP {exc.code}{named}.", code=code, retry_after=wait) from None
        except (OSError, ValueError):
            raise CloudError("Cloud connection failed.") from None

    def json(self, url, *, headers=None, data=None):
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8") if data is not None else None
        headers = dict(headers or {})
        if payload is not None:
            headers["Content-Type"] = "application/json"
        return json.loads(self._read(url, headers=headers, body=payload))

    def multipart(self, url, *, headers=None, fields, files):
        boundary = "roodini-" + secrets.token_hex(18)
        data = io.BytesIO()

        def field(name, body, extra=""):
            if not re.fullmatch(r"[a-zA-Z0-9_\[\]-]+", name):
                raise ValueError("Invalid form field.")
            title = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{extra}\r\n\r\n'
            data.write(title.encode("ascii"))
            data.write(body)
            data.write(b"\r\n")

        for name, text in fields.items():
            field(name, str(text).encode("utf-8"))
        # A dict of parts, or a list of (name, part) pairs where one name repeats (OpenAI's image[] for each picture).
        for name, (filename, blob, mime) in files.items() if isinstance(files, dict) else files:
            if not re.fullmatch(r"[-a-zA-Z0-9_.]+", filename) or mime not in ("image/png", "image/jpeg", "image/webp"):
                raise ValueError("Invalid file argument.")
            field(name, blob, f'; filename="{filename}"\r\nContent-Type: {mime}')
        data.write(f"--{boundary}--\r\n".encode("ascii"))
        headers = {**(headers or {}), "Content-Type": "multipart/form-data; boundary=" + boundary}
        return json.loads(self._read(url, headers=headers, body=data.getvalue()))

    def image(self, url_or_b64, *, hosts=()):
        self._remaining()
        value = url_or_b64
        if not isinstance(value, str) or len(value) > MAX_JSON:
            raise CloudError("Invalid cloud image.")
        if value.startswith("https://"):
            blob = self._read(value, downloads=hosts)
        else:
            if value.startswith("data:"):
                prefix, _, value = value.partition(",")
                if prefix not in ("data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"):
                    raise CloudError("Unsupported image format.")
            blob = base64.b64decode(value, validate=True)
        if len(blob) > MAX_FILE:
            raise CloudError("Image exceeds the cloud size limit.")
        with Image.open(io.BytesIO(blob), formats=("PNG", "JPEG", "WEBP")) as src:
            if src.width * src.height > MAX_PIXELS or getattr(src, "n_frames", 1) != 1:
                raise CloudError("Unsupported image dimensions.")
            if src.mode.startswith("I"):  # a 16-bit grey PNG: its greys kept, not cut off to white
                from .bridge import eight_bit

                image = eight_bit(src).convert("RGBA")
            else:
                image = src.convert("RGBA")
            image.info.clear()
            self._remaining()
            return image
