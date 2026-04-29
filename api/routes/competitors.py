"""
Competitors API: manage competitor sites and their products.
"""
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from db.models import Competitor, CompetitorProduct
from scraper.adapters import ADAPTER_REGISTRY

DATABASE_URL = os.getenv("DATABASE_URL", "")

router = APIRouter()


def _db():
    return get_session(DATABASE_URL)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class CompetitorCreate(BaseModel):
    name: str
    base_url: str
    adapter_name: str
    scrape_interval: int = 86400  # 1 day default
    is_active: bool = True


class CompetitorUpdate(BaseModel):
    name: Optional[str] = None
    base_url: Optional[str] = None
    adapter_name: Optional[str] = None
    scrape_interval: Optional[int] = None
    is_active: Optional[bool] = None


class CompetitorOut(BaseModel):
    id: int
    name: str
    base_url: str
    adapter_name: str
    scrape_interval: int
    is_active: bool

    class Config:
        from_attributes = True


class CompetitorProductCreate(BaseModel):
    url: str
    name: Optional[str] = None
    sku: Optional[str] = None


class CompetitorProductOut(BaseModel):
    id: int
    competitor_id: int
    url: str
    name: Optional[str]
    sku: Optional[str]
    is_available: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[CompetitorOut])
async def list_competitors(session: AsyncSession = Depends(_db)):
    result = await session.execute(select(Competitor).order_by(Competitor.name))
    return result.scalars().all()


@router.get("/adapters")
async def list_adapters() -> dict:
    """Return list of available adapter names."""
    return {"adapters": list(ADAPTER_REGISTRY.keys())}


@router.get("/{competitor_id}", response_model=CompetitorOut)
async def get_competitor(competitor_id: int, session: AsyncSession = Depends(_db)):
    comp = await session.get(Competitor, competitor_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Competitor not found")
    return comp


@router.post("/", response_model=CompetitorOut, status_code=201)
async def create_competitor(data: CompetitorCreate, session: AsyncSession = Depends(_db)):
    if data.adapter_name not in ADAPTER_REGISTRY:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown adapter: {data.adapter_name}. Available: {list(ADAPTER_REGISTRY.keys())}",
        )
    comp = Competitor(**data.model_dump())
    session.add(comp)
    await session.commit()
    await session.refresh(comp)
    return comp


@router.patch("/{competitor_id}", response_model=CompetitorOut)
async def update_competitor(
    competitor_id: int, data: CompetitorUpdate, session: AsyncSession = Depends(_db)
):
    comp = await session.get(Competitor, competitor_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Competitor not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(comp, field, value)
    await session.commit()
    await session.refresh(comp)
    return comp


@router.delete("/{competitor_id}", status_code=204)
async def delete_competitor(competitor_id: int, session: AsyncSession = Depends(_db)):
    comp = await session.get(Competitor, competitor_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Competitor not found")
    await session.delete(comp)
    await session.commit()


# ---------------------------------------------------------------------------
# Competitor Products
# ---------------------------------------------------------------------------

@router.get("/{competitor_id}/products", response_model=list[CompetitorProductOut])
async def list_competitor_products(
    competitor_id: int,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    session: AsyncSession = Depends(_db),
):
    comp = await session.get(Competitor, competitor_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Competitor not found")
    result = await session.execute(
        select(CompetitorProduct)
        .where(CompetitorProduct.competitor_id == competitor_id)
        .offset(skip)
        .limit(limit)
        .order_by(CompetitorProduct.created_at.desc())
    )
    return result.scalars().all()


@router.post("/{competitor_id}/products", response_model=CompetitorProductOut, status_code=201)
async def add_competitor_product(
    competitor_id: int,
    data: CompetitorProductCreate,
    session: AsyncSession = Depends(_db),
):
    comp = await session.get(Competitor, competitor_id)
    if not comp:
        raise HTTPException(status_code=404, detail="Competitor not found")

    cp = CompetitorProduct(competitor_id=competitor_id, **data.model_dump())
    session.add(cp)
    await session.commit()
    await session.refresh(cp)
    return cp


@router.delete("/{competitor_id}/products/{cp_id}", status_code=204)
async def delete_competitor_product(
    competitor_id: int, cp_id: int, session: AsyncSession = Depends(_db)
):
    cp = await session.get(CompetitorProduct, cp_id)
    if not cp or cp.competitor_id != competitor_id:
        raise HTTPException(status_code=404, detail="Competitor product not found")
    await session.delete(cp)
    await session.commit()
