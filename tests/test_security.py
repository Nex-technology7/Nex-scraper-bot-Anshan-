"""Tests for encryption, logging redaction, security validators and filenames."""
from __future__ import annotations

import pytest

from services.encryption import EncryptionError, EncryptionService
from utils.filenames import safe_filename, safe_join, zip_entry_name
from utils.logging import mask_secret, redact_text
from utils.security import ValidationError, extract_domain, validate_domain, validate_public_url


# --- Encryption ---------------------------------------------------------------


def test_encrypt_decrypt_roundtrip(encryption_service):
    original = "sk-codex-relay-secret-key-12345"
    token = encryption_service.encrypt(original)
    assert token != original
    assert "secret" not in token
    assert encryption_service.decrypt(token) == original


def test_encrypt_none_returns_none(encryption_service):
    assert encryption_service.encrypt(None) is None
    assert encryption_service.decrypt(None) is None


def test_decrypt_with_wrong_key_fails():
    service_a = EncryptionService("master-key-a-32-characters-long!!")
    service_b = EncryptionService("master-key-b-32-characters-long!!")
    token = service_a.encrypt("value")
    with pytest.raises(EncryptionError):
        service_b.decrypt(token)


def test_short_master_key_rejected():
    with pytest.raises(EncryptionError):
        EncryptionService("too-short")


# --- Logging redaction ---------------------------------------------------------


def test_redact_bearer_token():
    text = "Authorization: Bearer sk-abcdef1234567890"
    redacted = redact_text(text)
    assert "sk-abcdef1234567890" not in redacted
    assert "[REDACTED]" in redacted


def test_redact_key_value_pairs():
    text = "request failed with api_key=supersecret123 and token: abcdef"
    redacted = redact_text(text)
    assert "supersecret123" not in redacted
    assert "abcdef" not in redacted


def test_redact_bot_token():
    text = "polling failed for bot 123456789:AAExample_Token_1234567890ab"
    redacted = redact_text(text)
    assert "AAExample_Token_1234567890ab" not in redacted


def test_mask_secret_never_reveals_full_value():
    assert mask_secret("sk-my-secret-key") == "sk-m***[REDACTED]"
    assert mask_secret(None) == "(not set)"
    assert mask_secret("abc") == "[REDACTED]"


# --- Security validators -------------------------------------------------------


def test_private_and_internal_urls_rejected():
    for url in (
        "http://127.0.0.1/x",
        "http://localhost/x",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/x",
        "http://192.168.1.1/x",
        "file:///etc/passwd",
        "ftp://example.com/x",
    ):
        with pytest.raises(ValidationError):
            validate_public_url(url)


def test_public_url_accepted(monkeypatch):
    monkeypatch.setattr("utils.security.is_private_host", lambda host: False)
    url = "https://example.com/page"
    assert validate_public_url(url) == url


def test_extract_domain():
    assert extract_domain("https://www.example.com/path") == "www.example.com"
    assert extract_domain("not-a-url") is None


def test_validate_domain_rejects_ips_and_private():
    with pytest.raises(ValidationError):
        validate_domain("192.168.0.1")
    with pytest.raises(ValidationError):
        validate_domain("localhost")


# --- Filenames -----------------------------------------------------------------


def test_safe_filename_strips_traversal():
    assert safe_filename("../../etc/passwd") == "etcpasswd"
    assert safe_filename("") == "file"
    assert ".." not in safe_filename("a..b")


def test_safe_join_blocks_traversal(tmp_path):
    with pytest.raises(ValueError):
        safe_join(str(tmp_path), "../outside.txt")
    joined = safe_join(str(tmp_path), "sub/file.txt")
    assert str(joined).startswith(str(tmp_path))


def test_zip_entry_name_blocks_absolute_and_traversal(tmp_path):
    with pytest.raises(ValueError):
        zip_entry_name(str(tmp_path), "../../evil.txt")
    with pytest.raises(ValueError):
        zip_entry_name(str(tmp_path), "/absolute/path.txt")
    assert zip_entry_name(str(tmp_path), "css/style.css") == "css/style.css"