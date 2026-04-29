"""
Telegram alert bot (aiogram 3.x).

Provides:
  - send_alert(chat_id, text) — send a pre-formatted alert
  - format_price_alert(...) — build the alert message
  - start_bot() — start polling (for standalone bot mode)
"""
import logging
import os
from typing import Optional

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

logger = logging.getLogger(__name__)

_bot: Optional[Bot] = None


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        token = os.environ["TELEGRAM_BOT_TOKEN"]
        _bot = Bot(
            token=token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
    return _bot


# ---------------------------------------------------------------------------
# Public send functions
# ---------------------------------------------------------------------------

async def send_alert(chat_id: str | int, message: str) -> bool:
    """
    Send an alert message to the given Telegram chat.
    Returns True on success, False on failure.
    """
    bot = get_bot()
    try:
        await bot.send_message(
            chat_id=int(chat_id),
            text=message,
            disable_web_page_preview=True,
        )
        logger.info(f"Alert sent to chat_id={chat_id}")
        return True
    except Exception as exc:
        logger.error(f"Failed to send alert to {chat_id}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Message formatters
# ---------------------------------------------------------------------------

def format_price_changed(
    product_name: str,
    competitor_name: str,
    old_price: float,
    new_price: float,
    product_url: str,
    hollyshop_price: Optional[float] = None,
) -> str:
    """
    Format a price change alert:

    📉 Цена снизилась (-12.3%)
    📦 Продукт: Chanel No. 5 EDP 100ml
    🏪 Конкурент: Золотое Яблоко
    💰 Было: 8 500 ₽ → Стало: 7 450 ₽
    📊 Разница: −1 050 ₽
    🏷 Наша цена: 8 200 ₽
    🔗 Ссылка
    """
    pct = (new_price - old_price) / old_price * 100
    direction = "📉" if new_price < old_price else "📈"
    sign = "" if pct > 0 else ""  # pct already signed
    diff = new_price - old_price

    lines = [
        f"{direction} <b>Цена изменилась ({pct:+.1f}%)</b>",
        "",
        f"📦 <b>{product_name}</b>",
        f"🏪 Конкурент: {competitor_name}",
        f"💰 {_fmt_price(old_price)} → <b>{_fmt_price(new_price)}</b>",
        f"📊 Разница: {'+' if diff > 0 else ''}{_fmt_price(diff)}",
    ]

    if hollyshop_price is not None:
        diff_vs_us = new_price - hollyshop_price
        pct_vs_us = diff_vs_us / hollyshop_price * 100
        lines.append(f"🏷 Наша цена: {_fmt_price(hollyshop_price)} ({pct_vs_us:+.1f}%)")

    lines += ["", f"🔗 <a href=\"{product_url}\">Открыть товар</a>"]
    return "\n".join(lines)


def format_price_below_threshold(
    product_name: str,
    competitor_name: str,
    competitor_price: float,
    our_price: float,
    threshold_pct: float,
    product_url: str,
) -> str:
    """
    Format alert when competitor price dropped below threshold relative to ours.

    ⚠️ Цена конкурента ниже нашей!
    📦 Продукт: ...
    """
    diff_pct = (our_price - competitor_price) / our_price * 100

    lines = [
        f"⚠️ <b>Цена конкурента ниже нашей на {diff_pct:.1f}%!</b>",
        f"(порог: {threshold_pct:.1f}%)",
        "",
        f"📦 <b>{product_name}</b>",
        f"🏪 Конкурент: {competitor_name}",
        f"💰 Цена конкурента: <b>{_fmt_price(competitor_price)}</b>",
        f"🏷 Наша цена: {_fmt_price(our_price)}",
        "",
        f"🔗 <a href=\"{product_url}\">Открыть товар</a>",
    ]
    return "\n".join(lines)


def format_unavailable_alert(
    product_name: str,
    competitor_name: str,
    product_url: str,
    last_price: Optional[float] = None,
) -> str:
    """Format alert when a competitor product becomes unavailable."""
    lines = [
        f"🚫 <b>Товар недоступен у конкурента</b>",
        "",
        f"📦 <b>{product_name}</b>",
        f"🏪 {competitor_name}",
    ]
    if last_price:
        lines.append(f"💰 Последняя цена: {_fmt_price(last_price)}")

    lines += ["", f"🔗 <a href=\"{product_url}\">Открыть товар</a>"]
    return "\n".join(lines)


def format_available_again_alert(
    product_name: str,
    competitor_name: str,
    product_url: str,
    new_price: Optional[float] = None,
) -> str:
    """Format alert when a product comes back in stock."""
    lines = [
        f"✅ <b>Товар снова в наличии у конкурента!</b>",
        "",
        f"📦 <b>{product_name}</b>",
        f"🏪 {competitor_name}",
    ]
    if new_price:
        lines.append(f"💰 Текущая цена: <b>{_fmt_price(new_price)}</b>")

    lines += ["", f"🔗 <a href=\"{product_url}\">Открыть товар</a>"]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fmt_price(price: float) -> str:
    """Format price as Russian ruble string: '1 234 ₽'."""
    return f"{price:,.0f} ₽".replace(",", "\u202f")  # narrow no-break space
