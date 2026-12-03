"""Start handler: registration, channel gate UX, and welcome menu."""
from __future__ import annotations

import logging
from typing import Any, Dict

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from bot.config import settings
from bot.membership import verify_channel_membership
from keyboards.membership import membership_prompt, verified_welcome

logger = logging.getLogger(__name__)
router = Router(name="start")


@router.message(CommandStart())
async def handle_start(message: Message, data: Dict[str, Any]):
    if settings.requires_channel and not data.get("is_admin"):
        allowed = await verify_channel_membership(
            message.bot, message.from_user.id, settings.admin_ids
        )
        if not allowed:
            await message.answer(**membership_prompt())
            return

    await message.answer(**verified_welcome())


@router.callback_query(F.data == "start:menu")
async def handle_menu(callback: CallbackQuery, data: Dict[str, Any]):
    await callback.message.answer(**verified_welcome())
    await callback.answer()