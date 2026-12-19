from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.schema import UniqueConstraint

from whypoint.core.db import Base


def _uuid() -> str:
    return uuid4().hex


def _now() -> datetime:
    return datetime.now(UTC)


class Stock(Base):
    __tablename__ = "stocks"

    code: Mapped[str] = mapped_column(String(6), primary_key=True)
    name: Mapped[str] = mapped_column(String, index=True)
    market: Mapped[str] = mapped_column(String)
    dart_corp_code: Mapped[str | None] = mapped_column(String, nullable=True)


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (
        Index(
            "uq_open_position_per_user_stock",
            "user_id",
            "stock_code",
            unique=True,
            sqlite_where=text("status = 'open'"),
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, index=True)
    stock_code: Mapped[str] = mapped_column(ForeignKey("stocks.code"))
    status: Mapped[str] = mapped_column(String)  # 'open' | 'closed'
    opened_at: Mapped[date] = mapped_column(Date)
    closed_at: Mapped[date | None] = mapped_column(Date, nullable=True)

    stock: Mapped[Stock] = relationship()
    trades: Mapped[list["Trade"]] = relationship(
        back_populates="position",
        cascade="all, delete-orphan",
        order_by="Trade.traded_at, Trade.id",
    )
    reason_cards: Mapped[list["ReasonCard"]] = relationship(
        back_populates="position", cascade="all, delete-orphan", order_by="ReasonCard.version"
    )
    sell_rule: Mapped["SellRule | None"] = relationship(
        back_populates="position", cascade="all, delete-orphan", uselist=False
    )
    sell_review: Mapped["SellReview | None"] = relationship(
        back_populates="position", cascade="all, delete-orphan", uselist=False
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="position", cascade="all, delete-orphan"
    )


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"), index=True)
    side: Mapped[str] = mapped_column(String)  # 'buy' | 'sell'
    traded_at: Mapped[date] = mapped_column(Date)
    price: Mapped[int] = mapped_column(Integer)
    qty: Mapped[int] = mapped_column(Integer)

    position: Mapped[Position] = relationship(back_populates="trades")


class ReasonCard(Base):
    __tablename__ = "reason_cards"
    __table_args__ = (UniqueConstraint("position_id", "version"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    types: Mapped[list[str]] = mapped_column(JSON, default=list)
    memo: Mapped[str | None] = mapped_column(String, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(String, nullable=True)
    keywords: Mapped[list[str]] = mapped_column(JSON, default=list)
    weaken_conditions: Mapped[str | None] = mapped_column(String, nullable=True)
    source_title: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="keep")  # 'keep' | 'review'
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    position: Mapped[Position] = relationship(back_populates="reason_cards")
    # No passive_deletes: SQLite does not enforce FKs, so the ORM must delete children itself.
    judgments: Mapped[list["Judgment"]] = relationship(cascade="all, delete-orphan")


class SellRule(Base):
    __tablename__ = "sell_rules"

    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"), primary_key=True)
    target_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stop_price: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chart_preset: Mapped[str | None] = mapped_column(String, nullable=True)
    chart_param: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notify_on_weaken: Mapped[bool] = mapped_column(Boolean, default=True)

    position: Mapped[Position] = relationship(back_populates="sell_rule")


class SellReview(Base):
    __tablename__ = "sell_reviews"

    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"), primary_key=True)
    sell_reason: Mapped[str] = mapped_column(String)
    followed_rule: Mapped[bool] = mapped_column(Boolean)
    return_pct: Mapped[float] = mapped_column(Float)
    holding_days: Mapped[int] = mapped_column(Integer)

    position: Mapped[Position] = relationship(back_populates="sell_review")


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        UniqueConstraint(
            "position_id", "kind", "basis", "trade_date", name="uq_alert_per_condition_day"
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, index=True)
    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"), index=True)
    # 'price_target' | 'price_stop' | 'chart' | 'disclosure' (disclosure: basis=rcept_no)
    kind: Mapped[str] = mapped_column(String)
    basis: Mapped[str] = mapped_column(String)  # 'close' | 'touch'
    trade_date: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    judgment_id: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    user_action: Mapped[str | None] = mapped_column(String, nullable=True)
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    position: Mapped[Position] = relationship(back_populates="alerts")


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String, index=True)
    endpoint: Mapped[str] = mapped_column(String, unique=True)
    p256dh: Mapped[str] = mapped_column(String)
    auth: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DemoUser(Base):
    """Marks an anonymous visitor whose data is sample data (excluded from the pipeline)."""

    __tablename__ = "demo_users"

    user_id: Mapped[str] = mapped_column(String, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    seeded: Mapped[bool] = mapped_column(Boolean, default=False)


class PriceSnapshot(Base):
    """Append-only log of the latest daily bar seen by each pipeline run."""

    __tablename__ = "price_snapshots"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(6), index=True)
    trade_date: Mapped[date] = mapped_column(Date)
    open: Mapped[int] = mapped_column(Integer)
    high: Mapped[int] = mapped_column(Integer)
    low: Mapped[int] = mapped_column(Integer)
    close: Mapped[int] = mapped_column(Integer)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    run: Mapped[str] = mapped_column(String)  # 'morning' | 'evening'


class NewsItem(Base):
    """A collected disclosure or news article; content_hash dedupes re-collection."""

    __tablename__ = "news_items"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    source: Mapped[str] = mapped_column(String)  # 'dart'
    stock_code: Mapped[str] = mapped_column(String(6), index=True)
    title: Mapped[str] = mapped_column(String)
    url: Mapped[str] = mapped_column(String)
    published_at: Mapped[date] = mapped_column(Date)
    body_text: Mapped[str | None] = mapped_column(String, nullable=True)
    content_hash: Mapped[str] = mapped_column(String, unique=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Judgment(Base):
    """Shadow-mode LLM verdict on whether a news item weakens a reason card."""

    __tablename__ = "judgments"
    __table_args__ = (
        UniqueConstraint(
            "reason_card_id",
            "news_item_id",
            "prompt_version",
            name="uq_judgment_per_card_item_prompt",
        ),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    reason_card_id: Mapped[str] = mapped_column(
        ForeignKey("reason_cards.id", ondelete="CASCADE"), index=True
    )
    news_item_id: Mapped[str] = mapped_column(ForeignKey("news_items.id"), index=True)
    label: Mapped[str] = mapped_column(String)  # 'support' | 'weaken' | 'unrelated'
    quote: Mapped[str] = mapped_column(String)
    confidence: Mapped[float] = mapped_column(Float)
    quote_verified: Mapped[bool] = mapped_column(Boolean)
    model: Mapped[str] = mapped_column(String)
    prompt_version: Mapped[str] = mapped_column(String)
    rationale: Mapped[str] = mapped_column(String)
    raw_output: Mapped[str] = mapped_column(String)  # re-serialized parsed dict, not raw model text
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
