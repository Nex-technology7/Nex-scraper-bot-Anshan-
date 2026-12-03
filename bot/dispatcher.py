"""Dispatcher wiring: registers routers and middlewares."""
from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.middlewares import (
    AdminMiddleware,
    BanMiddleware,
    MembershipMiddleware,
    ThrottlingMiddleware,
    UserMiddleware,
)
from bot.config import settings

logger = logging.getLogger(__name__)


def create_dispatcher(bot: Bot) -> Dispatcher:
    dp = Dispatcher()

    dp.update.outer_middleware(UserMiddleware())
    dp.update.outer_middleware(BanMiddleware())
    dp.update.outer_middleware(MembershipMiddleware())
    dp.update.outer_middleware(ThrottlingMiddleware(rate_limit_seconds=1.0))

    from bot.handlers.start import router as start_router
    from bot.handlers.membership import router as membership_router

    dp.include_router(start_router)
    dp.include_router(membership_router)

    try:
        from bot.handlers.conversation import router as conversation_router
        dp.include_router(conversation_router)
    except ImportError:
        logger.info("conversation router not yet available")
    try:
        from bot.handlers.account import router as account_router
        dp.include_router(account_router)
    except ImportError:
        logger.info("account router not yet available")
    try:
        from bot.handlers.payments import router as payments_router
        dp.include_router(payments_router)
    except ImportError:
        logger.info("payments router not yet available")
    try:
        from bot.handlers.callbacks import router as callbacks_router
        dp.include_router(callbacks_router)
    except ImportError:
        logger.info("callbacks router not yet available")
    try:
        from bot.handlers.admin import router as admin_router
        dp.include_router(admin_router)
    except ImportError:
        logger.info("admin router not yet available")

    return dp


def create_bot() -> Bot:
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not configured")
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )