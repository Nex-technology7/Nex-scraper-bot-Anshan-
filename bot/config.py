"""Application configuration loaded from environment variables and .env file.

Credentials for Codex Relay and Flutterwave are deliberately NOT part of this
module: they are configured through the Telegram admin interface and stored
encrypted in the database (see services/encryption.py and admin/ai_settings.py).
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import List, Optional

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)
load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Telegram -------------------------------------------------------------
    bot_token: str = Field(default="", alias="BOT_TOKEN")
    admin_ids: List[int] = Field(default_factory=list, alias="ADMIN_IDS")
    required_channel_url: str = Field(default="", alias="REQUIRED_CHANNEL_URL")
    required_channel_id: str = Field(default="", alias="REQUIRED_CHANNEL_ID")

    # --- Security -------------------------------------------------------------
    encryption_key: str = Field(default="", alias="ENCRYPTION_KEY")

    # --- AI provider ----------------------------------------------------------
    codex_relay_base_url: str = Field(
        default="https://codex-relay.codes/v1", alias="CODEX_RELAY_BASE_URL"
    )

    # --- Database -------------------------------------------------------------
    database_url: str = Field(
        default="sqlite+aiosqlite:///./nex_scraper.db", alias="DATABASE_URL"
    )

    # --- Server ---------------------------------------------------------------
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    port: int = Field(default=10000, alias="PORT")
    render_mode: str = Field(default="polling", alias="RENDER_MODE")
    webhook_url: str = Field(default="", alias="WEBHOOK_URL")
    webhook_secret: str = Field(default="", alias="WEBHOOK_SECRET")

    # --- Scraping limits (defaults; admin-adjustable at runtime) --------------
    max_pages: int = Field(default=30, alias="MAX_PAGES")
    max_depth: int = Field(default=3, alias="MAX_DEPTH")
    max_file_size_mb: int = Field(default=15, alias="MAX_FILE_SIZE_MB")
    max_total_size_mb: int = Field(default=100, alias="MAX_TOTAL_SIZE_MB")
    max_job_duration: int = Field(default=600, alias="MAX_JOB_DURATION")
    max_concurrent_jobs: int = Field(default=3, alias="MAX_CONCURRENT_JOBS")
    max_user_jobs_per_day: int = Field(default=10, alias="MAX_USER_JOBS_PER_DAY")
    job_retention_minutes: int = Field(default=30, alias="JOB_RETENTION_MINUTES")
    browser_timeout: int = Field(default=30000, alias="BROWSER_TIMEOUT")

    # --- Derived --------------------------------------------------------------
    storage_dir: str = "storage"
    temp_dir: str = "storage/temp"
    completed_dir: str = "storage/completed"
    logs_dir: str = "storage/logs"

    @field_validator("admin_ids", mode="before")
    @classmethod
    def _parse_admin_ids(cls, value):
        if isinstance(value, str):
            return [int(x.strip()) for x in value.split(",") if x.strip()]
        return value

    @field_validator("render_mode")
    @classmethod
    def _validate_render_mode(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"polling", "webhook"}:
            raise ValueError("RENDER_MODE must be 'polling' or 'webhook'")
        return value

    @property
    def is_admin_configured(self) -> bool:
        return bool(self.admin_ids)

    @property
    def requires_channel(self) -> bool:
        return bool(self.required_channel_url and self.required_channel_id)

    def ensure_dirs(self) -> None:
        """Create storage directories at startup."""
        for path in (self.storage_dir, self.temp_dir, self.completed_dir, self.logs_dir):
            os.makedirs(path, exist_ok=True)

    def validate_startup(self) -> List[str]:
        """Return a list of fatal configuration errors. Secrets are never logged."""
        errors: List[str] = []
        if not self.bot_token:
            errors.append("BOT_TOKEN is not set")
        if not self.admin_ids:
            errors.append("ADMIN_IDS is not set")
        if not self.encryption_key:
            errors.append("ENCRYPTION_KEY is not set")
        if not self.encryption_key or len(self.encryption_key) < 32:
            errors.append("ENCRYPTION_KEY must be at least 32 characters")
        return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()