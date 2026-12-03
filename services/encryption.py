"""Symmetric encryption service for credentials stored at rest.

Uses Fernet (AES-128-CBC + HMAC-SHA256) with the deployment master key
(ENCRYPTION_KEY). Key material is never logged.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import logging
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)


class EncryptionError(Exception):
    pass


def _derive_key(encryption_key: str) -> bytes:
    """Derive a valid Fernet key from any >= 32 char master key material."""
    if not encryption_key or len(encryption_key) < 32:
        raise EncryptionError("ENCRYPTION_KEY must be at least 32 characters")
    digest = hashlib.sha256(encryption_key.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class EncryptionService:
    def __init__(self, master_key: str):
        self._fernet = Fernet(_derive_key(master_key))

    def encrypt(self, plaintext: Optional[str]) -> Optional[str]:
        if plaintext is None:
            return None
        token = self._fernet.encrypt(plaintext.encode("utf-8"))
        return token.decode("ascii")

    def decrypt(self, ciphertext: Optional[str]) -> Optional[str]:
        if ciphertext is None:
            return None
        try:
            token = ciphertext.encode("ascii")
            return self._fernet.decrypt(token).decode("utf-8")
        except (InvalidToken, binascii.Error) as exc:
            raise EncryptionError(
                "Unable to decrypt stored credential. ENCRYPTION_KEY may have changed."
            ) from exc


_service: EncryptionService | None = None


def get_encryption_service() -> EncryptionService:
    """Return a singleton service; raises if the master key is missing."""
    global _service
    if _service is None:
        from bot.config import settings

        if not settings.encryption_key:
            raise EncryptionError("ENCRYPTION_KEY is not configured")
        _service = EncryptionService(settings.encryption_key)
    return _service


def encrypt_secret(value: Optional[str]) -> Optional[str]:
    return get_encryption_service().encrypt(value)


def decrypt_secret(value: Optional[str]) -> Optional[str]:
    return get_encryption_service().decrypt(value)