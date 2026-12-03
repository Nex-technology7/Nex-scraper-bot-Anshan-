"""Shared middlewares: user registration, membership gate, throttling, admin."""
from __future__ import annotations

import logging
import time
from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot.config import settings
from database import repositories as repo
from database.session import get_session_factory

logger = logging.getLogger(__name__)


def is_admin(telegram_id: int) -> bool:
    return telegram_id in settings.admin_ids


class UserMiddleware(BaseMiddleware):
    """Registers/updates the user and injects user + session into handler data."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        factory = get_session_factory()
        async with factory() as session:
            user = await repo.get_or_create_user(
                session, tg_user.id, username=tg_user.username, first_name=tg_user.first_name
            )
            await session.commit()
            data["db_user"] = user
            data["user_db_id"] = user.id
            data["is_admin"] = is_admin(tg_user.id)
            data["db_session"] = session
            try:
                return await handler(event, data)
            finally:
                data.pop("db_session", None)
                data.pop("db_user", None)


class MembershipMiddleware(BaseMiddleware):
    """Blocks ordinary users who have not joined the required channel.

    Fail-closed: if a channel is configured but verification errors occur,
    access is denied. Admins and /start are exempt.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if not settings.requires_channel:
            return await handler(event, data)

        tg_user = data.get("event_from_user")
        if tg_user is None or is_admin(tg_user.id):
            return await handler(event, data)

        if isinstance(event, Message) and event.text and event.text.startswith("/start"):
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and event.data and event.data.startswith("membership:"):
            return await handler(event, data)

        bot = data["bot"]
        from bot.membership import verify_channel_membership

        allowed = await verify_channel_membership(bot, tg_user.id, settings.admin_ids)
        if not allowed:
            from keyboards.membership import membership_prompt

            prompt = membership_prompt()
            if isinstance(event, Message):
                await event.answer(**prompt)
            elif isinstance(event, CallbackQuery):
                await event.answer("Please join our channel first to use the bot.", show_alert=True)
            return None
        return await handler(event, data)


class ThrottlingMiddleware(BaseMiddleware):
    """Simple per-user rate limiting to prevent abuse."""

    def __init__(self, rate_limit_seconds: float = 1.0):
        self.rate = rate_limit_seconds
        self._hits: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None:
            return await handler(event, data)
        now = time.monotonic()
        last = self._hits.get(tg_user.id, 0.0)
        if now - last < self.rate:
            if isinstance(event, CallbackQuery):
                await event.answer("You're sending messages too fast. Please slow down.")
            return None
        self._hits[tg_user.id] = now
        if len(self._hits) > 10_000:
            self._hits.clear()
        return await handler(event, data)


class AdminMiddleware(BaseMiddleware):
    """Restricts admin-only handlers to configured administrators."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or not is_admin(tg_user.id):
            if isinstance(event, CallbackQuery):
                await event.answer("This action is restricted to administrators.", show_alert=True)
            elif isinstance(event, Message):
                await event.answer("This action is restricted to administrators.")
            return None
        return await handler(event, data)


class BanMiddleware(BaseMiddleware):
    """Blocks banned users from all interactions."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = data.get("db_user")
        if user is not None and user.is_banned:
            if isinstance(event, Message):
                await event.answer("Your access to this bot has been revoked.")
            elif isinstance(event, CallbackQuery):
                await event.answer("Your access to this bot has been revoked.", show_alert=True)
            return None
        return await handler(event, data)