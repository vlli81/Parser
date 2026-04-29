"""
FastAPI application entry point.
Lifespan: starts APScheduler on startup, stops on shutdown.
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import alerts, competitors, matches, prices, products
from db.database import init_db
from scraper.core import ScraperScheduler

logger = logging.getLogger(__name__)

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@db:5432/hollyshop")
CAPMONSTER_API_KEY = os.getenv("CAPMONSTER_API_KEY", "")

_scheduler: ScraperScheduler | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    global _scheduler

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s: %(message)s",
    )

    # Initialize DB tables (use alembic in production)
    logger.info("Initializing database...")
    await init_db(DATABASE_URL)

    # Start scraper scheduler
    logger.info("Starting scraper scheduler...")
    _scheduler = ScraperScheduler(DATABASE_URL, CAPMONSTER_API_KEY or None)
    await _scheduler.start()

    yield

    # Shutdown
    if _scheduler:
        await _scheduler.stop()
    logger.info("Application shut down.")


def create_app() -> FastAPI:
    app = FastAPI(
        title="HollyShop Price Monitor",
        description="Мониторинг цен конкурентов для hollyshop.ru",
        version="1.0.0",
        lifespan=lifespan,
    )

    # CORS — adjust origins for production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    app.include_router(products.router, prefix="/api/products", tags=["products"])
    app.include_router(competitors.router, prefix="/api/competitors", tags=["competitors"])
    app.include_router(matches.router, prefix="/api/matches", tags=["matches"])
    app.include_router(prices.router, prefix="/api/prices", tags=["prices"])
    app.include_router(alerts.router, prefix="/api/alerts", tags=["alerts"])

    @app.get("/health", tags=["system"])
    async def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
