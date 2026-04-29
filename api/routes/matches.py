"""
Matches API: manage product↔competitor_product links.
Supports manual matching by URL, SKU match suggestion, fuzzy name matching.
"""
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from db.models import CompetitorProduct, MatchType, Product, ProductMatch
from matcher.fuzzy import MatchCandidate, rank_matches

DATABASE_URL = os.getenv("DATABASE_URL", "")

router = APIRouter()


def _db():
    return get_session(DATABASE_URL)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class MatchCreate(BaseModel):
    product_id: int
    competitor_product_id: int
    match_type: MatchType = MatchType.url
    confidence: float = 1.0
    confirmed: Optional[bool] = True


class MatchConfirm(BaseModel):
    confirmed: bool


class MatchOut(BaseModel):
    id: int
    product_id: int
    competitor_product_id: int
    match_type: str
    confidence: float
    confirmed: Optional[bool]

    class Config:
        from_attributes = True


class FuzzyCandidate(BaseModel):
    competitor_product_id: int
    competitor_name: str
    match_type: str
    confidence: float
    auto_confirm: bool


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[MatchOut])
async def list_matches(
    product_id: Optional[int] = Query(None),
    confirmed: Optional[bool] = Query(None),
    session: AsyncSession = Depends(_db),
):
    q = select(ProductMatch)
    if product_id is not None:
        q = q.where(ProductMatch.product_id == product_id)
    if confirmed is not None:
        q = q.where(ProductMatch.confirmed == confirmed)
    result = await session.execute(q.order_by(ProductMatch.id.desc()))
    return result.scalars().all()


@router.post("/", response_model=MatchOut, status_code=201)
async def create_match(data: MatchCreate, session: AsyncSession = Depends(_db)):
    """Manually create a product match (e.g., user pastes competitor URL)."""
    # Validate both exist
    product = await session.get(Product, data.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    cp = await session.get(CompetitorProduct, data.competitor_product_id)
    if not cp:
        raise HTTPException(status_code=404, detail="Competitor product not found")

    match = ProductMatch(**data.model_dump())
    session.add(match)
    await session.commit()
    await session.refresh(match)
    return match


@router.patch("/{match_id}/confirm", response_model=MatchOut)
async def confirm_match(
    match_id: int,
    data: MatchConfirm,
    session: AsyncSession = Depends(_db),
):
    """Confirm or reject a fuzzy match (human review)."""
    match = await session.get(ProductMatch, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    match.confirmed = data.confirmed
    await session.commit()
    await session.refresh(match)
    return match


@router.delete("/{match_id}", status_code=204)
async def delete_match(match_id: int, session: AsyncSession = Depends(_db)):
    match = await session.get(ProductMatch, match_id)
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    await session.delete(match)
    await session.commit()


@router.get("/suggest/{product_id}", response_model=list[FuzzyCandidate])
async def suggest_matches(
    product_id: int,
    competitor_id: Optional[int] = Query(None, description="Filter by competitor"),
    top_n: int = Query(5, ge=1, le=20),
    session: AsyncSession = Depends(_db),
):
    """
    Run fuzzy matching for a hollyshop product against competitor products.
    Returns ranked candidates for human review.
    """
    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    # Load competitor products to match against
    q = select(CompetitorProduct)
    if competitor_id:
        q = q.where(CompetitorProduct.competitor_id == competitor_id)
    result = await session.execute(q)
    comp_products = result.scalars().all()

    if not comp_products:
        return []

    # Prepare for fuzzy matching
    cp_dicts = [
        {"id": cp.id, "name": cp.name or "", "sku": cp.sku}
        for cp in comp_products
        if cp.name
    ]

    candidates: list[MatchCandidate] = rank_matches(
        product_id=product.id,
        product_name=product.name,
        product_sku=product.sku,
        competitor_products=cp_dicts,
        top_n=top_n,
    )

    return [
        FuzzyCandidate(
            competitor_product_id=c.competitor_product_id,
            competitor_name=c.competitor_name,
            match_type=c.match_type,
            confidence=c.confidence,
            auto_confirm=c.auto_confirm,
        )
        for c in candidates
    ]
