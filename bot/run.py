"""
Standalone bot runner. 
Starts aiogram polling — use this as the entrypoint for the bot service.
In the current architecture, alerts are sent directly from scraper/core.py via HTTP.
This module can be extended with /start command, product lookup, etc.
"""
import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message

logger = logging.getLogger(__name__)

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]

dp = Dispatcher()


@dp.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        f"👋 Привет! Я бот мониторинга цен HollyShop.\n\n"
        f"Твой chat_id: <code>{message.chat.id}</code>\n\n"
        f"Используй этот ID в настройках алертов.",
        parse_mode="HTML",
    )


@dp.message()
async def echo(message: Message) -> None:
    # Simple echo for development; remove or extend in production
    pass


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )
    bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    logger.info("Starting bot polling...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
