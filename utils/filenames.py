"""Safe filename and path helpers.

Prevents path traversal in ZIP archives and on the local filesystem.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._\-/ ]")
_TRAVERSAL = re.compile(r"(\.\.|%2e%2e|%252e%252e)", re.IGNORECASE)


def safe_filename(name: str, default: str = "file", max_length: int = 120) -> str:
    """Sanitize a filename, removing traversal sequences and unsafe chars."""
    if not name:
        return default
    name = unquote(str(name))
    name = unicodedata.normalize("NFKD", name)
    name = _UNSAFE_CHARS.sub("_", name)
    name = _TRAVERSAL.sub("", name)
    name = name.strip("._ ")
    if not name:
        name = default
    return name[:max_length]


def safe_join(base_dir: str, relative_path: str) -> Path:
    """Join and validate that the result stays inside base_dir."""
    base = Path(base_dir).resolve()
    candidate = (base / relative_path).resolve()
    if not str(candidate).startswith(str(base)):
        raise ValueError("Path traversal detected")
    return candidate


def filename_from_url(url: str, default: str = "index.html") -> str:
    path = urlparse(url).path
    name = path.rstrip("/").rsplit("/", 1)[-1]
    return safe_filename(name, default)


def zip_entry_name(archive_root: str, relative_path: str) -> str:
    """Validate an entry name for a ZIP archive (prevents ../ and absolute)."""
    relative_path = relative_path.replace("\\", "/")
    relative_path = _TRAVERSAL.sub("", relative_path)
    relative_path = relative_path.lstrip("/")
    if not relative_path:
        raise ValueError("Empty archive entry")
    safe_join(archive_root, relative_path)
    return relative_path


def domain_to_dirname(url: str) -> str:
    from utils.security import extract_domain

    domain = extract_domain(url) or "site"
    return safe_filename(domain.replace(".", "_"), default="site")