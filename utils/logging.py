"""Logging setup with secret redaction.

Secrets passed through structured logging are redacted by the filter below.
Credential values themselves are never logged in normal code paths; this is a
defense-in-depth layer.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

# Patterns whose matched content must never appear in logs.
SENSITIVE_KEYS = (
    "api[_-]?key",
    "authorization",
    "secret",
    "password",
    "token",
    "bearer",
    "webhook[_-]?hash",
)

# Matches "key: value" / "key=value" pairs where key looks sensitive.
_KEY_VALUE_RE = re.compile(
    r"(?i)(" + "|".join(SENSITIVE_KEYS) + r")(\s*[:=]\s*)([^\s,;\"']+)"
)
# Matches raw bearer tokens in headers or URLs.
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*")
# Telegram bot tokens look like 123456:ABC-DEF...
_BOT_TOKEN_RE = re.compile(r"\b\d{8,12}:[A-Za-z0-9_\-]{20,60}\b")

_REDACTED = "[REDACTED]"


def redact_text(text: str) -> str:
    text = _KEY_VALUE_RE.sub(lambda m: m.group(1) + m.group(2) + _REDACTED, text)
    text = _BEARER_RE.sub(lambda m: m.group(1) + _REDACTED, text)
    text = _BOT_TOKEN_RE.sub(_REDACTED, text)
    return text


class SecretRedactionFilter(logging.Filter):
    """Strips secret-looking values from log records before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.args:
            record.args = tuple(self._redact_arg(a) for a in record.args)
        msg = record.getMessage()
        if _KEY_VALUE_RE.search(msg) or _BEARER_RE.search(msg) or _BOT_TOKEN_RE.search(msg):
            record.msg = redact_text(msg)
            record.args = None
        return True

    @staticmethod
    def _redact_arg(arg):
        if isinstance(arg, str):
            return redact_text(arg)
        if isinstance(arg, tuple):
            return tuple(SecretRedactionFilter._redact_arg(a) for a in arg)
        return arg


def setup_logging(level: str = "INFO") -> None:
    """Configure root logging with a redaction filter and simple format."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    handler.addFilter(SecretRedactionFilter())
    root.addHandler(handler)

    # Reduce noise from third-party libraries.
    for name in ("aiogram.event", "asyncio", "httpx", "asyncpg"):
        logging.getLogger(name).setLevel(logging.WARNING)


def mask_secret(secret: Optional[str], visible_chars: int = 4) -> str:
    """Return a masked representation for safe display; never shows full value."""
    if not secret:
        return "(not set)"
    if len(secret) <= visible_chars:
        return _REDACTED
    return f"{secret[:visible_chars]}***{_REDACTED}"