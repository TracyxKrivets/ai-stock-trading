from datetime import datetime
from typing import Optional
from sqlalchemy import String, Numeric, Integer, ForeignKey, DateTime, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(Integer, ForeignKey("portfolios.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(10), nullable=False)
    side: Mapped[str] = mapped_column(String(5), nullable=False)         # buy | sell
    order_type: Mapped[str] = mapped_column(String(10), nullable=False)  # market | limit
    quantity: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    limit_price: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    filled_quantity: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    avg_fill_price: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | filled | cancelled | rejected
    is_paper: Mapped[bool] = mapped_column(Boolean, default=True)
    strategy_type: Mapped[Optional[str]] = mapped_column(String(30))
    reject_reason: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
