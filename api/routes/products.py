"""
Products API: hollyshop catalog management.
"""
import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from db.models import Product

DATABASE_URL = os.getenv("DATABASE_URL", "")

router = APIRouter()


def _db():
    return get_session(DATABASE_URL)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class ProductCreate(BaseModel):
    name: str
    sku: Optional[str] = None
    price: Optional[float] = None
    url: Optional[str] = None
    bitrix_id: Optional[int] = None


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    sku: Optional[str] = None
    price: Optional[float] = None
    url: Optional[str] = None
    bitrix_id: Optional[int] = None


class ProductOut(BaseModel):
    id: int
    name: str
    sku: Optional[str]
    price: Optional[float]
    url: Optional[str]
    bitrix_id: Optional[int]
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[ProductOut])
async def list_products(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    search: Optional[str] = Query(None, description="Search by name or SKU"),
    session: AsyncSession = Depends(_db),
):
    """List hollyshop catalog products."""
    q = select(Product)
    if search:
        pattern = f"%{search}%"
        q = q.where(
            Product.name.ilike(pattern) | Product.sku.ilike(pattern)
        )
    q = q.offset(skip).limit(limit).order_by(Product.name)
    result = await session.execute(q)
    return result.scalars().all()


@router.get("/count")
async def count_products(session: AsyncSession = Depends(_db)) -> dict:
    result = await session.execute(select(func.count()).select_from(Product))
    return {"count": result.scalar()}


@router.get("/{product_id}", response_model=ProductOut)
async def get_product(product_id: int, session: AsyncSession = Depends(_db)):
    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.post("/", response_model=ProductOut, status_code=201)
async def create_product(
    data: ProductCreate,
    session: AsyncSession = Depends(_db),
):
    product = Product(**data.model_dump())
    session.add(product)
    await session.commit()
    await session.refresh(product)
    return product


@router.patch("/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: int,
    data: ProductUpdate,
    session: AsyncSession = Depends(_db),
):
    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(product, field, value)

    await session.commit()
    await session.refresh(product)
    return product


@router.delete("/{product_id}", status_code=204)
async def delete_product(product_id: int, session: AsyncSession = Depends(_db)):
    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    await session.delete(product)
    await session.commit()
