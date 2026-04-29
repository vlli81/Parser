"""
Alerts API: manage alert configurations.
"""
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from db.models import AlertConfig, AlertType, Product

DATABASE_URL = os.getenv("DATABASE_URL", "")

router = APIRouter()


def _db():
    return get_session(DATABASE_URL)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class AlertConfigCreate(BaseModel):
    product_id: int
    threshold_pct: float
    alert_type: AlertType
    telegram_chat_id: str


class AlertConfigUpdate(BaseModel):
    threshold_pct: Optional[float] = None
    alert_type: Optional[AlertType] = None
    telegram_chat_id: Optional[str] = None


class AlertConfigOut(BaseModel):
    id: int
    product_id: int
    threshold_pct: float
    alert_type: str
    telegram_chat_id: str

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/", response_model=list[AlertConfigOut])
async def list_alerts(
    product_id: Optional[int] = None,
    session: AsyncSession = Depends(_db),
):
    q = select(AlertConfig)
    if product_id is not None:
        q = q.where(AlertConfig.product_id == product_id)
    result = await session.execute(q.order_by(AlertConfig.id))
    return result.scalars().all()


@router.get("/{alert_id}", response_model=AlertConfigOut)
async def get_alert(alert_id: int, session: AsyncSession = Depends(_db)):
    alert = await session.get(AlertConfig, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert config not found")
    return alert


@router.post("/", response_model=AlertConfigOut, status_code=201)
async def create_alert(data: AlertConfigCreate, session: AsyncSession = Depends(_db)):
    product = await session.get(Product, data.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    alert = AlertConfig(**data.model_dump())
    session.add(alert)
    await session.commit()
    await session.refresh(alert)
    return alert


@router.patch("/{alert_id}", response_model=AlertConfigOut)
async def update_alert(
    alert_id: int, data: AlertConfigUpdate, session: AsyncSession = Depends(_db)
):
    alert = await session.get(AlertConfig, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert config not found")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(alert, field, value)
    await session.commit()
    await session.refresh(alert)
    return alert


@router.delete("/{alert_id}", status_code=204)
async def delete_alert(alert_id: int, session: AsyncSession = Depends(_db)):
    alert = await session.get(AlertConfig, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert config not found")
    await session.delete(alert)
    await session.commit()


@router.get("/types/")
async def list_alert_types() -> dict:
    """Return available alert type options."""
    return {
        "types": [
            {
                "value": AlertType.below_threshold.value,
                "label": "Цена конкурента ниже нашей на X%",
                "description": "Уведомление когда цена конкурента опускается ниже вашей на указанный порог",
            },
            {
                "value": AlertType.change_pct.value,
                "label": "Изменение цены на X%",
                "description": "Уведомление при любом изменении цены конкурента на указанный процент",
            },
            {
                "value": AlertType.unavailable.value,
                "label": "Товар пропал",
                "description": "Уведомление когда товар становится недоступным у конкурента",
            },
        ]
    }
