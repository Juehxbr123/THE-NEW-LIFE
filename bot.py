"""
Twitter Tracker Bot — Main entry point
"""

import os
import sys
import asyncio
import logging
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from database import init_db
from handlers import router as main_router
from admin_handlers import router as admin_router
from tracker import start_tracker
from webhook_handler import start_webhook_server, set_bot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("data/bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID  = int(os.getenv("ADMIN_ID", "0"))


async def on_startup(bot: Bot):
    logger.info("Bot starting up...")
    if ADMIN_ID:
        try:
            await bot.send_message(
                ADMIN_ID,
                "🚀 <b>Bot started!</b>\n\nUse /admin for statistics.",
                parse_mode="HTML",
            )
        except Exception as e:
            logger.error(f"Failed to notify admin: {e}")


async def main():
    if not BOT_TOKEN:
        logger.error("BOT_TOKEN not set! Check .env file.")
        sys.exit(1)

    await init_db()
    logger.info("Database initialized")

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher()
    dp.include_router(admin_router)
    dp.include_router(main_router)

    set_bot(bot)

    webhook_runner = None
    try:
        webhook_runner = await start_webhook_server()
        logger.info("Webhook server started")
    except Exception as e:
        logger.warning(f"Failed to start webhook server: {e}")

    tracker_task = asyncio.create_task(start_tracker(bot))

    await on_startup(bot)

    logger.info("Starting bot polling...")
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        if webhook_runner:
            await webhook_runner.cleanup()
        tracker_task.cancel()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")