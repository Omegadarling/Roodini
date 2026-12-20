# OpenFill - generative fill for GIMP 3
# Copyright (C) 2026 Beckett Harriman
# SPDX-License-Identifier: Apache-2.0
"""File logging shared by the plug-in process and the supervisor."""

from __future__ import annotations

import logging
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-5s [%(process)d %(name)s] %(message)s"

# Hugging Face user tokens ("hf_" + 30-40 letters/digits) and any bearer credential.
_SECRET_PATTERNS = (
    re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(\"?hf_token\"?\s*[:=]\s*\"?)[^\s\",}]+"),
    # fal's "Authorization: Key ...", Anthropic's x-api-key, and api_key=... in a query or a form
    re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?key\s+)[A-Za-z0-9._~+/=:-]+"),
    re.compile(r"(?i)(x-api-key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._~+/=:-]+"),
    re.compile(r"(?i)(api[_-]?key[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._~+/=:-]+"),
)
# Every key this process saved or read from the key store (roodini.key_store): an exact copy of one is redacted
# wherever it appears, whatever it looks like.
_KNOWN: set[str] = set()
_KNOWN_LOCK = threading.Lock()


def register_secret(value: str) -> None:
    """Redact ``value`` from every later log line of this process (keys of 8 characters or more)."""
    if isinstance(value, str) and len(value) >= 8:
        with _KNOWN_LOCK:
            _KNOWN.add(value)


def redact(text: str) -> str:
    """Replace anything that looks like an access token, and every known key, with ``[redacted]``."""
    with _KNOWN_LOCK:
        known = sorted(_KNOWN, key=len, reverse=True)
    for value in known:
        if value in text:
            text = text.replace(value, "[redacted]")
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "[redacted]", text)
    return text


class RedactingFilter(logging.Filter):
    """Logging filter that scrubs tokens from the formatted message (defence in depth:
    no code path is meant to log a token in the first place)."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Rewrite ``record`` in place; never drops it."""
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken format string must not kill logging
            return True
        cleaned = redact(message)
        if cleaned != message:
            record.msg, record.args = cleaned, ()
        return True


def get_logger(path: Path, name: str = "roodini", debug: bool = False) -> logging.Logger:
    """A logger writing to ``path`` (rotating, 2 MB x 3), with token redaction.

    Calling it again with the same path reuses the existing handler.
    """
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG if debug else logging.INFO)
    if not any(isinstance(f, RedactingFilter) for f in logger.filters):
        logger.addFilter(RedactingFilter())
    wanted = str(Path(path))
    for existing in logger.handlers:
        if getattr(existing, "baseFilename", None) == wanted:
            return logger
    handler: logging.Handler
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(wanted, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)
    logger.propagate = False
    return logger
