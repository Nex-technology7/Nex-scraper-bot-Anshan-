"""Input validators shared across handlers and services."""
from __future__ import annotations

import re
from typing import Optional

_URL_RE = re.compile(r"https?://[^\s<>()\"']+", re.IGNORECASE)
_TELEGRAM_ID_RE = re.compile(r"^\d{1,15}$")


def find_first_url(text: str) -> Optional[str]:
    """Extract the first URL from free text (natural-language messages)."""
    if not text:
        return None
    match = _URL_RE.search(text)
    return match.group(0).rstrip(".,;:!?") if match else None


def is_valid_telegram_id(value: str) -> bool:
    return bool(_TELEGRAM_ID_RE.match(value or ""))


def is_valid_ngn_amount(value: float) -> bool:
    return 0 <= value <= 10_000_000


def is_valid_plan_name(name: Optional[str]) -> bool:
    return bool(name and len(name.strip()) <= 64 and re.match(r"^[\w \-]+$", name.strip()))