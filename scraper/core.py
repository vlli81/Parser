"""
Scraper core: APScheduler-based scheduler that loads competitors from DB,
runs appropriate adapters, saves results to price_history, and triggers alerts.
"""
import logging
import os
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session_factory
from db.models import AlertConfig, AlertType, Competitor, CompetitorProduct, PriceHistory, ProductMatch
from scraper.adapters import ScraperError, get_adapter

logger = logging.getLogger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL", "")
CAPMONSTER_API_KEY = os.getenv("CAPMONSTER_API_KEY", "")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")


class ScraperScheduler:
    """
    Manages APScheduler jobs for each active competitor.
    One job per competitor, interval = competitor.scrape_interval seconds.
    """

    def __init__(self, database_url: str, capmonster_api_key: str | None = None):
        self.database_url = database_url
        self.capmonster_api_key = capmonster_api_key
        self._scheduler = AsyncIOScheduler()
        self._log = logging.getLogger("scraper.scheduler")

    async def start(self) -> None:
        """Load competitors from DB and schedule scraping jobs."""
        self._log.info("Starting scraper scheduler...")
        await self._reload_jobs()
        self._scheduler.start()
        self._log.info("Scheduler started.")

    async def stop(self) -> None:
        self._scheduler.shutdown(wait=False)
        self._log.info("Scheduler stopped.")

    async def _reload_jobs(self) -> None:
        """Refresh jobs from DB (call on startup or after competitor config change)."""
        factory = get_session_factory(self.database_url)
        async with factory() as session:
            result = await session.execute(
                select(Competitor).where(Competitor.is_active == True)
            )
            competitors = result.scalars().all()

        # Remove old jobs
        for job in self._scheduler.get_jobs():
            self._scheduler.remove_job(job.id)

        for comp in competitors:
            job_id = f"competitor_{comp.id}"
            self._scheduler.add_job(
                func=self._scrape_competitor,
                trigger=IntervalTrigger(seconds=comp.scrape_interval),
                id=job_id,
                args=[comp.id],
                replace_existing=True,
                next_run_time=datetime.now(tz=timezone.utc),  # run immediately on start
                max_instances=1,
                coalesce=True,
            )
            self._log.info(
                f"Scheduled competitor {comp.name!r} (id={comp.id}) "
                f"every {comp.scrape_interval}s"
            )

    async def _scrape_competitor(self, competitor_id: int) -> None:
        """Scrape all products for a given competitor."""
        factory = get_session_factory(self.database_url)
        async with factory() as session:
            # Load competitor
            comp = await session.get(Competitor, competitor_id)
            if not comp or not comp.is_active:
                return

            self._log.info(f"Scraping competitor: {comp.name} (adapter={comp.adapter_name})")

            adapter = get_adapter(comp.adapter_name, self.capmonster_api_key)

            # Load all competitor products for this competitor
            result = await session.execute(
                select(CompetitorProduct).where(
                    CompetitorProduct.competitor_id == competitor_id
                )
            )
            comp_products = result.scalars().all()

            if not comp_products:
                self._log.info(f"No products configured for {comp.name}")
                return

            for cp in comp_products:
                await self._scrape_single_product(session, comp, cp, adapter)

    async def _scrape_single_product(
        self,
        session: AsyncSession,
        comp: Competitor,
        cp: CompetitorProduct,
        adapter,
    ) -> None:
        """Scrape one competitor product URL, save history, trigger alerts."""
        try:
            data = await adapter.get_product_price(cp.url)
        except ScraperError as exc:
            self._log.error(f"Scrape failed for {cp.url}: {exc}")
            # Still record unavailability
            data = None

        # Update CompetitorProduct record
        if data:
            if data.name and data.name != cp.name:
                cp.name = data.name
            if data.sku and data.sku != cp.sku:
                cp.sku = data.sku
            cp.is_available = data.is_available
        else:
            cp.is_available = False

        # Get previous price for alert comparison
        prev_price_record = await self._get_latest_price(session, cp.id)
        prev_price = prev_price_record.price if prev_price_record else None

        new_price = data.price if data else None

        # Save to price_history
        history_entry = PriceHistory(
            competitor_product_id=cp.id,
            price=new_price,
            is_available=cp.is_available,
            scraped_at=datetime.now(tz=timezone.utc),
        )
        session.add(history_entry)
        await session.commit()

        self._log.info(
            f"Saved price for {cp.url}: {prev_price} → {new_price} "
            f"(available={cp.is_available})"
        )

        # Check alerts
        await self._check_alerts(session, cp, prev_price, new_price)

    async def _get_latest_price(
        self, session: AsyncSession, competitor_product_id: int
    ) -> PriceHistory | None:
        result = await session.execute(
            select(PriceHistory)
            .where(PriceHistory.competitor_product_id == competitor_product_id)
            .order_by(PriceHistory.scraped_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _check_alerts(
        self,
        session: AsyncSession,
        cp: CompetitorProduct,
        prev_price: float | None,
        new_price: float | None,
    ) -> None:
        """Check alert configs for product matches and send notifications if triggered."""
        # Find product matches for this competitor product
        result = await session.execute(
            select(ProductMatch).where(
                ProductMatch.competitor_product_id == cp.id,
                ProductMatch.confirmed != False,  # noqa: E712
            )
        )
        matches = result.scalars().all()
        if not matches:
            return

        for match in matches:
            # Load alert configs for the matched product
            ac_result = await session.execute(
                select(AlertConfig).where(AlertConfig.product_id == match.product_id)
            )
            alert_configs = ac_result.scalars().all()

            for alert_cfg in alert_configs:
                should_alert, message = self._evaluate_alert(
                    alert_cfg, cp, prev_price, new_price
                )
                if should_alert and message:
                    await self._send_telegram_alert(alert_cfg.telegram_chat_id, message)

    def _evaluate_alert(
        self,
        cfg: AlertConfig,
        cp: CompetitorProduct,
        prev_price: float | None,
        new_price: float | None,
    ) -> tuple[bool, str | None]:
        """Return (should_alert, message) based on alert type and prices."""

        if cfg.alert_type == AlertType.unavailable:
            if not cp.is_available:
                msg = (
                    f"🚫 <b>Товар недоступен у конкурента</b>\n"
                    f"📦 {cp.name or 'Без названия'}\n"
                    f"🔗 {cp.url}"
                )
                return True, msg
            return False, None

        if cfg.alert_type == AlertType.change_pct:
            if prev_price and new_price and prev_price > 0:
                change_pct = abs((new_price - prev_price) / prev_price * 100)
                if change_pct >= cfg.threshold_pct:
                    direction = "📉" if new_price < prev_price else "📈"
                    sign = "-" if new_price < prev_price else "+"
                    msg = (
                        f"{direction} <b>Цена изменилась на {sign}{change_pct:.1f}%</b>\n"
                        f"📦 {cp.name or 'Без названия'}\n"
                        f"💰 {prev_price:.0f} ₽ → {new_price:.0f} ₽\n"
                        f"🔗 {cp.url}"
                    )
                    return True, msg
            return False, None

        if cfg.alert_type == AlertType.below_threshold:
            # This requires comparing with hollyshop price — loaded via match.product
            # (simplified: we just check if new_price dropped by threshold from prev)
            if prev_price and new_price and prev_price > 0:
                drop_pct = (prev_price - new_price) / prev_price * 100
                if drop_pct >= cfg.threshold_pct and new_price < prev_price:
                    msg = (
                        f"⚠️ <b>Цена конкурента упала ниже порога (-{drop_pct:.1f}%)</b>\n"
                        f"📦 {cp.name or 'Без названия'}\n"
                        f"💰 {prev_price:.0f} ₽ → {new_price:.0f} ₽\n"
                        f"🔗 {cp.url}"
                    )
                    return True, msg
            return False, None

        return False, None

    async def _send_telegram_alert(self, chat_id: str, message: str) -> None:
        """Send alert via Telegram Bot API (direct HTTP call, no aiogram dependency)."""
        if not TELEGRAM_BOT_TOKEN:
            self._log.warning("TELEGRAM_BOT_TOKEN not set, skipping alert")
            return

        import httpx

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                    json={
                        "chat_id": chat_id,
                        "text": message,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                    },
                )
                if resp.status_code != 200:
                    self._log.error(f"Telegram API error: {resp.text}")
                else:
                    self._log.info(f"Alert sent to {chat_id}")
        except Exception as exc:
            self._log.exception(f"Failed to send alert: {exc}")


# ---------------------------------------------------------------------------
# Entry point for standalone scraper service
# ---------------------------------------------------------------------------

async def main() -> None:
    import asyncio

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )

    db_url = os.environ["DATABASE_URL"]
    capmonster = os.getenv("CAPMONSTER_API_KEY")

    scheduler = ScraperScheduler(db_url, capmonster)
    await scheduler.start()

    try:
        # Keep running forever
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, SystemExit):
        await scheduler.stop()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
