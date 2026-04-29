"""
Prices API: price history and analytics.
"""
import csv
import io
import os
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from db.models import CompetitorProduct, PriceHistory, ProductMatch

DATABASE_URL = os.getenv("DATABASE_URL", "")

router = APIRouter()


def _db():
    return get_session(DATABASE_URL)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class PriceHistoryOut(BaseModel):
    id: int
    competitor_product_id: int
    price: Optional[float]
    is_available: bool
    scraped_at: datetime

    class Config:
        from_attributes = True


class PricePoint(BaseModel):
    scraped_at: datetime
    price: Optional[float]
    is_available: bool


class CompetitorPriceSeries(BaseModel):
    competitor_product_id: int
    competitor_name: str
    url: str
    points: list[PricePoint]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/history/{competitor_product_id}", response_model=list[PriceHistoryOut])
async def get_price_history(
    competitor_product_id: int,
    since: Optional[datetime] = Query(None, description="ISO datetime, e.g. 2026-01-01T00:00:00Z"),
    limit: int = Query(200, ge=1, le=5000),
    session: AsyncSession = Depends(_db),
):
    """Get price history for a specific competitor product."""
    cp = await session.get(CompetitorProduct, competitor_product_id)
    if not cp:
        raise HTTPException(status_code=404, detail="Competitor product not found")

    q = (
        select(PriceHistory)
        .where(PriceHistory.competitor_product_id == competitor_product_id)
        .order_by(PriceHistory.scraped_at.desc())
        .limit(limit)
    )
    if since:
        q = q.where(PriceHistory.scraped_at >= since)

    result = await session.execute(q)
    return result.scalars().all()


@router.get("/chart/{product_id}", response_model=list[CompetitorPriceSeries])
async def get_price_chart(
    product_id: int,
    days: int = Query(30, ge=1, le=365, description="Number of days of history"),
    session: AsyncSession = Depends(_db),
):
    """
    Return price history series for a hollyshop product across all matched competitors.
    Used for rendering the comparison chart on the dashboard.
    """
    from datetime import timedelta

    since = datetime.now(tz=timezone.utc) - timedelta(days=days)

    # Find all confirmed matches for this product
    matches_result = await session.execute(
        select(ProductMatch).where(
            ProductMatch.product_id == product_id,
            ProductMatch.confirmed != False,  # noqa: E712
        )
    )
    matches = matches_result.scalars().all()

    if not matches:
        return []

    series_list: list[CompetitorPriceSeries] = []
    for match in matches:
        cp = await session.get(CompetitorProduct, match.competitor_product_id)
        if not cp:
            continue

        # Load competitor name
        competitor = await session.get(
            __import__("db.models", fromlist=["Competitor"]).Competitor,
            cp.competitor_id,
        )
        comp_name = competitor.name if competitor else f"competitor_{cp.competitor_id}"

        # Load price history
        history_result = await session.execute(
            select(PriceHistory)
            .where(
                PriceHistory.competitor_product_id == cp.id,
                PriceHistory.scraped_at >= since,
            )
            .order_by(PriceHistory.scraped_at.asc())
        )
        history = history_result.scalars().all()

        series_list.append(
            CompetitorPriceSeries(
                competitor_product_id=cp.id,
                competitor_name=comp_name,
                url=cp.url,
                points=[
                    PricePoint(
                        scraped_at=h.scraped_at,
                        price=h.price,
                        is_available=h.is_available,
                    )
                    for h in history
                ],
            )
        )

    return series_list


@router.get("/export/{product_id}")
async def export_price_history_csv(
    product_id: int,
    days: int = Query(30, ge=1, le=365),
    session: AsyncSession = Depends(_db),
):
    """Export price history as CSV for a hollyshop product."""
    from datetime import timedelta

    since = datetime.now(tz=timezone.utc) - timedelta(days=days)

    matches_result = await session.execute(
        select(ProductMatch).where(
            ProductMatch.product_id == product_id,
            ProductMatch.confirmed != False,  # noqa: E712
        )
    )
    matches = matches_result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["competitor", "url", "price", "is_available", "scraped_at"])

    for match in matches:
        cp = await session.get(CompetitorProduct, match.competitor_product_id)
        if not cp:
            continue

        competitor = await session.get(
            __import__("db.models", fromlist=["Competitor"]).Competitor,
            cp.competitor_id,
        )
        comp_name = competitor.name if competitor else str(cp.competitor_id)

        history_result = await session.execute(
            select(PriceHistory)
            .where(
                PriceHistory.competitor_product_id == cp.id,
                PriceHistory.scraped_at >= since,
            )
            .order_by(PriceHistory.scraped_at.asc())
        )
        for h in history_result.scalars().all():
            writer.writerow([comp_name, cp.url, h.price, h.is_available, h.scraped_at.isoformat()])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=prices_product_{product_id}.csv"},
    )
