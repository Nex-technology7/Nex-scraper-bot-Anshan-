"""Nex Scraper Bot - central configuration.

All credential-style settings (Codex Relay API key, Flutterwave keys) are NOT
read from environment variables; they are stored encrypted in the database and
configured through the Telegram administrator interface. This module only
loads deployment-level values.
"""

from __future__ import annotations

import base64
import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
TEMP_DIR = STORAGE_DIR / "temp"
COMPLETED_DIR = STORAGE_DIR / "completed"
LOGS_DIR = STORAGE_DIR / "logs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Required ---
    bot_token: str = Field(default="", description="Telegram bot token from @BotFather")
    admin_ids: str = Field(default="", description="Comma-separated admin Telegram IDs")
    encryption_key: str = Field(default="", description="Base64 32-byte master key")
    required_channel_url: str = Field(default="", description="Public channel URL")
    required_channel_id: str = Field(default="", description="Channel ID for getChatMember")

    # --- Optional / AI ---
    database_url: str = Field(
        default="sqlite+aiosqlite:///" + str(BASE_DIR / "storage" / "nexscraper.db"),
        description="SQLAlchemy async URL; PostgreSQL in production",
    )
    codex_relay_base_url: str = Field(default="https://codex-relay.codes/v1")
    log_level: str = Field(default="INFO")
    port: int = Field(default=10000)

    # --- Web deployment mode ---
    render_mode: str = Field(default="polling", description="polling | webhook")
    webhook_url: str = Field(default="", description="Public HTTPS URL, e.g. https://app.onrender.com/webhook")
    webhook_secret: str = Field(default="", description="Random token to validate webhook path")

    # --- Scrape/crawl defaults (admin can override at runtime) ---
    max_pages: int = Field(default=30)
    max_depth: int = Field(default=3)
    max_file_size_mb: int = Field(default=15)
    max_total_size_mb: int = Field(default=100)
    max_job_duration: int = Field(default=600)
    max_concurrent_jobs: int = Field(default=3)
    max_user_jobs_per_day: int = Field(default=10)
    job_retention_minutes: int = Field(default=30)
    browser_timeout: int = Field(default=30000)

    @property
    def admin_id_list(self) -> list[int]:
        raw = [p.strip() for p in self.admin_ids.replace(";", ",").split(",") if p.strip()]
        out: list[int] = []
        for part in raw:
            try:
                out.append(int(part))
            except ValueError:
                continue
        return out

    @property
    def is_channel_gate_enabled(self) -> bool:
        return bool(self.required_channel_url.strip() and str(self.required_channel_id).strip())

    @property
    def encryption_key_bytes(self) -> bytes:
        raw = self.encryption_key.strip()
        # Accept urlsafe or standard base64; also accept raw 32-byte strings.
        try:
            decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
            if len(decoded) == 32:
                return decoded
        except Exception:  # noqa: BLE001 - fall back to digest
            pass
        import hashlib

        return hashlib.sha256(raw.encode("utf-8")).digest()

    def validate_required(self) -> list[str]:
        """Return a list of startup errors; empty list means OK to run."""
        errors: list[str] = []
        if not self.bot_token:
            errors.append("BOT_TOKEN is not set")
        if not self.admin_id_list:
            errors.append("ADMIN_IDS is not set or contains no valid numeric IDs")
        if not self.encryption_key.strip():
            errors.append("ENCRYPTION_KEY is not set")
        return errors

    def ensure_dirs(self) -> None:
        for d in (STORAGE_DIR, TEMP_DIR, COMPLETED_DIR, LOGS_DIR):
            d.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()