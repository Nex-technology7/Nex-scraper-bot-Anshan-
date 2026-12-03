"""Application entry point: startup, polling/webhook, graceful shutdown."""
from __future__ import annotations

import asyncio
import logging
import sys

from bot.config import settings
from utils.logging import setup_logging

logger = logging.getLogger(__name__)


async def shutdown(bot) -> None:
    logger.info("Shutting down gracefully...")
    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except Exception:
        pass
    try:
        from services.cleanup import cleanup_temp_files

        await cleanup_temp_files()
    except Exception:
        logger.warning("Cleanup skipped")
    try:
        from database.session import dispose_engine

        await dispose_engine()
    except Exception:
        pass
    await bot.session.close()
    logger.info("Shutdown complete")


async def run() -> None:
    setup_logging(settings.log_level)

    errors = settings.validate_startup()
    if errors:
        for error in errors:
            logger.error("Startup config error: %s", error)
        sys.exit(1)

    settings.ensure_dirs()

    from database.session import get_session_factory, init_db
    from database import repositories as repo

    await init_db()

    factory = get_session_factory()
    async with factory() as session:
        await repo.seed_default_plans(session)
        await repo.recover_stale_jobs(session)
        await session.commit()

    from bot.dispatcher import create_bot, create_dispatcher

    bot = create_bot()
    dp = create_dispatcher(bot)

    from aiogram.types import BotCommand

    await bot.set_my_commands([BotCommand(command="start", description="Start Nex Scraper Bot")])

    if settings.render_mode == "webhook":
        if not (settings.webhook_url and settings.webhook_secret):
            logger.error("WEBHOOK_URL and WEBHOOK_SECRET are required in webhook mode")
            sys.exit(1)
        from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
        from aiohttp import web

        app = web.Application()
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=settings.webhook_secret).register(app, path="/webhook")
        setup_application(app, bot, path="/webhook")
        await bot.set_webhook(
            url=f"{settings.webhook_url}/webhook",
            secret_token=settings.webhook_secret,
            drop_pending_updates=True,
        )
        logger.info("Bot started in webhook mode")
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, host="0.0.0.0", port=settings.port)
        await site.start()
        try:
            await asyncio.Event().wait()
        finally:
            await shutdown(bot)
    else:
        logger.info("Bot started in polling mode")
        try:
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        finally:
            await shutdown(bot)


def main() -> None:
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, SystemExit):
        logging.getLogger(__name__).info("Process interrupted")


if __name__ == "__main__":
    main()