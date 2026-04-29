"""
SQLAlchemy async models for hollyshop-parser.
"""
from datetime import datetime
from enum import Enum as PyEnum

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UserRole(str, PyEnum):
    admin = "admin"
    viewer = "viewer"


class MatchType(str, PyEnum):
    url = "url"
    sku = "sku"
    fuzzy = "fuzzy"


class AlertType(str, PyEnum):
    below_threshold = "below_threshold"  # цена конкурента ниже X%
    change_pct = "change_pct"            # цена изменилась на X%
    unavailable = "unavailable"          # товар пропал


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role"), default=UserRole.viewer, nullable=False
    )
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username} role={self.role}>"


# ---------------------------------------------------------------------------
# Products (hollyshop catalog)
# ---------------------------------------------------------------------------

class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    bitrix_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    matches: Mapped[list["ProductMatch"]] = relationship(
        "ProductMatch", back_populates="product", cascade="all, delete-orphan"
    )
    alert_configs: Mapped[list["AlertConfig"]] = relationship(
        "AlertConfig", back_populates="product", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Product id={self.id} sku={self.sku} name={self.name[:40]}>"


# ---------------------------------------------------------------------------
# Competitors
# ---------------------------------------------------------------------------

class Competitor(Base):
    __tablename__ = "competitors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    adapter_name: Mapped[str] = mapped_column(String(100), nullable=False)
    # scrape_interval in seconds, e.g. 3600=1h, 14400=4h, 86400=1day
    scrape_interval: Mapped[int] = mapped_column(Integer, default=86400, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    competitor_products: Mapped[list["CompetitorProduct"]] = relationship(
        "CompetitorProduct", back_populates="competitor", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Competitor id={self.id} name={self.name} adapter={self.adapter_name}>"


# ---------------------------------------------------------------------------
# Competitor Products
# ---------------------------------------------------------------------------

class CompetitorProduct(Base):
    __tablename__ = "competitor_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    competitor_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("competitors.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sku: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    competitor: Mapped["Competitor"] = relationship("Competitor", back_populates="competitor_products")
    price_history: Mapped[list["PriceHistory"]] = relationship(
        "PriceHistory", back_populates="competitor_product", cascade="all, delete-orphan"
    )
    matches: Mapped[list["ProductMatch"]] = relationship(
        "ProductMatch", back_populates="competitor_product", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<CompetitorProduct id={self.id} competitor_id={self.competitor_id} url={self.url[:60]}>"


# ---------------------------------------------------------------------------
# Product Matches
# ---------------------------------------------------------------------------

class ProductMatch(Base):
    __tablename__ = "product_matches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    competitor_product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("competitor_products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    match_type: Mapped[MatchType] = mapped_column(
        Enum(MatchType, name="match_type"), nullable=False
    )
    # 0.0 - 1.0, fuzzy score or 1.0 for exact
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    # None = pending confirmation, True = confirmed, False = rejected
    confirmed: Mapped[bool | None] = mapped_column(Boolean, nullable=True, default=None)

    product: Mapped["Product"] = relationship("Product", back_populates="matches")
    competitor_product: Mapped["CompetitorProduct"] = relationship(
        "CompetitorProduct", back_populates="matches"
    )

    def __repr__(self) -> str:
        return (
            f"<ProductMatch id={self.id} product={self.product_id} "
            f"competitor_product={self.competitor_product_id} type={self.match_type}>"
        )


# ---------------------------------------------------------------------------
# Price History
# ---------------------------------------------------------------------------

class PriceHistory(Base):
    __tablename__ = "price_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    competitor_product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("competitor_products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    scraped_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    competitor_product: Mapped["CompetitorProduct"] = relationship(
        "CompetitorProduct", back_populates="price_history"
    )

    def __repr__(self) -> str:
        return (
            f"<PriceHistory id={self.id} competitor_product={self.competitor_product_id} "
            f"price={self.price} scraped_at={self.scraped_at}>"
        )


# ---------------------------------------------------------------------------
# Alert Configs
# ---------------------------------------------------------------------------

class AlertConfig(Base):
    __tablename__ = "alert_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    threshold_pct: Mapped[float] = mapped_column(Float, nullable=False)
    alert_type: Mapped[AlertType] = mapped_column(
        Enum(AlertType, name="alert_type"), nullable=False
    )
    telegram_chat_id: Mapped[str] = mapped_column(String(100), nullable=False)

    product: Mapped["Product"] = relationship("Product", back_populates="alert_configs")

    def __repr__(self) -> str:
        return (
            f"<AlertConfig id={self.id} product={self.product_id} "
            f"type={self.alert_type} threshold={self.threshold_pct}%>"
        )
