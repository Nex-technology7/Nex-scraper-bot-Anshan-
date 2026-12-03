"""Telegram membership verification via getChatMember, with caching.

Fail-closed policy: if a required channel is configured but membership
cannot be verified (Telegram API error, missing channel, etc.), access is
denied. Administrators are exempt.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from database import repositories as repo
from database.models import MembershipStatus

logger = logging.getLogger(__name__)

# Cache membership verification for a short configurable period (seconds).
_CACHE_TTL = 300
_cache: dict[int, tuple[bool, float]] = {}


def invalidate_membership_cache(user_id: Optional[int] = None) -> None:
    """Invalidate cache for one user, or all users if None."""
    if user_id is None:
        _cache.clear()
    else:
        _cache.pop(user_id, None)


async def verify_channel_membership(bot: Bot, telegram_id: int, admin_ids: list[int]) -> bool:
    """Return True if the user may use bot features.

    - Admins are always allowed.
    - If no channel is configured, all users are allowed.
    - Otherwise the user must be an actual member (verified via
      getChatMember, not trusted button clicks); errors fail closed.
    """
    from bot.config import settings

    if telegram_id in admin_ids:
        return True
    if not settings.requires_channel:
        return True

    cached = _cache.get(telegram_id)
    now = time.monotonic()
    if cached is not None and now < cached[1]:
        return cached[0]

    verified = False
    try:
        member = await bot.get_chat_member(chat_id=settings.required_channel_id, user_id=telegram_id)
        verified = member.status in ("member", "administrator", "creator")
    except TelegramAPIError:
        logger.warning("Channel membership check failed; failing closed")
        verified = False
    except Exception:
        logger.exception("Unexpected error in membership check; failing closed")
        verified = False

    _cache[telegram_id] = (verified, now + _CACHE_TTL)
    return verified


async def refresh_membership_status(bot: Bot, session, user_db_id: int, telegram_id: int, admin_ids: list[int]) -> bool:
    """Verify and persist the membership status for a user."""
    from bot.config import settings

    if telegram_id in admin_ids:
        await repo.set_membership_status(session, user_db_id, MembershipStatus.VERIFIED)
        return True
    if not settings.requires_channel:
        await repo.set_membership_status(session, user_db_id, MembershipStatus.VERIFIED)
        return True

    is_member = await verify_channel_membership(bot, telegram_id, admin_ids)
    status = MembershipStatus.VERIFIED if is_member else MembershipStatus.PENDING
    await repo.set_membership_status(session, user_db_id, status)
    return is_member