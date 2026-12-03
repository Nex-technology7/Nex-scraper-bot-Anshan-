"""Inline keyboard factories for membership gate UI."""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from bot.config import settings


def membership_prompt() -> dict:
    from bot.config import settings as s

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Join Official Channel", url=s.required_channel_url or "https://t.me/")],
            [InlineKeyboardButton(text="✅ I've Joined — Verify", callback_data="membership:verify")],
        ]
    )
    text = (
        "👋 Welcome to <b>Nex Scraper Bot</b>!\n\n"
        "To access our AI assistant and website intelligence features, please "
        "join our official Telegram channel first."
    )
    return {"text": text, "reply_markup": keyboard, "parse_mode": "HTML"}


def verified_welcome() -> dict:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Start Using the Bot", callback_data="start:menu")],
        ]
    )
    text = (
        "✅ <b>Your membership has been verified!</b>\n\n"
        "Welcome to Nex Scraper Bot.\n"
        "You can now use the available AI and website intelligence features.\n\n"
        "Just tell me what you'd like to do — for example:\n"
        "• Scrape https://example.com\n"
        "• Perform deep reconnaissance on my website\n"
        "• What technologies does this site use?"
    )
    return {"text": text, "reply_markup": keyboard, "parse_mode": "HTML"}


def join_failed() -> dict:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📢 Join Official Channel", url=settings.required_channel_url or "https://t.me/")],
            [InlineKeyboardButton(text="✅ I've Joined — Verify", callback_data="membership:verify")],
        ]
    )
    text = (
        "❌ You haven't joined the required channel yet.\n"
        "Please join and verify again."
    )
    return {"text": text, "reply_markup": keyboard, "parse_mode": "HTML"}