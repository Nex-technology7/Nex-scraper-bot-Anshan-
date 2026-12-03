"""Membership callback handler: verification flow with real getChatMember checks."""
from __future__ import annotations

import logging
from typing import Any, Dict

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot.config import settings
from bot.membership import invalidate_membership_cache, verify_channel_membership
from database.models import MembershipStatus
from database import repositories as repo
from keyboards.membership import join_failed, verified_welcome

logger = logging.getLogger(__name__)
router = Router(name="membership")


@router.callback_query(F.data == "membership:verify")
async def handle_verify(callback: CallbackQuery, data: Dict[str, Any]):
    user = data.get("db_user")
    session = data.get("db_session")

    invalidate_membership_cache(callback.from_user.id)
    allowed = await verify_channel_membership(callback.bot, callback.from_user.id, settings.admin_ids)

    if not allowed:
        await callback.answer(
            "You haven't joined the required channel yet. Please join and verify again.",
            show_alert=True,
        )
        await callback.message.edit_text(**join_failed())
        return

    if user is not None and session is not None:
        await repo.set_membership_status(session, user.id, MembershipStatus.VERIFIED)
        await session.commit()

    await callback.message.edit_text(**verified_welcome())
    await callback.answer("Membership verified!")