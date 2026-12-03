"""Temporary and completed file cleanup service."""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Optional

from bot.config import settings

logger = logging.getLogger(__name__)


def remove_job_dir(job_dir: Optional[str]) -> None:
    """Best-effort removal of a job's working directory."""
    if not job_dir:
        return
    path = Path(job_dir)
    try:
        if path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    child.unlink(missing_ok=True)
            path.rmdir()
    except OSError:
        logger.warning("Failed to remove job directory %s", job_dir)


async def cleanup_temp_files(max_age_minutes: int = 0) -> int:
    """Remove expired files/dirs under storage/temp and storage/completed."""
    removed = 0
    retention = max_age_minutes or settings.job_retention_minutes
    cutoff = time.time() - retention * 60

    for root_dir in (settings.temp_dir, settings.completed_dir):
        if not Path(root_dir).is_dir():
            continue
        for entry in Path(root_dir).iterdir():
            try:
                if entry.stat().st_mtime < cutoff:
                    if entry.is_dir():
                        for child in entry.rglob("*"):
                            if child.is_file():
                                child.unlink(missing_ok=True)
                                removed += 1
                        entry.rmdir()
                    else:
                        entry.unlink(missing_ok=True)
                        removed += 1
            except OSError:
                logger.warning("Cleanup skipped %s", entry)
    if removed:
        logger.info("Cleanup removed %d expired files", removed)
    return removed


async def start_cleanup_scheduler(interval_minutes: int = 15) -> None:
    """Periodically remove expired artifacts."""
    while True:
        try:
            await cleanup_temp_files()
        except Exception:
            logger.exception("Scheduled cleanup failed")
        await asyncio.sleep(interval_minutes * 60)