from datetime import datetime
from typing import Optional
from sqlalchemy import String, Numeric, Integer, ForeignKey, DateTime, Boolean, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class Execution(Base):
    __tablename__ = "executions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(Integer, ForeignKey("orders.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    price: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    fee: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    slippage: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    executed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(Integer, ForeignKey("portfolios.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(10), nullable=False)
    side: Mapped[str] = mapped_column(String(5), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    entry_price: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    exit_price: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    fee: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    realized_pnl: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    is_paper: Mapped[bool] = mapped_column(Boolean, default=True)
    strategy_type: Mapped[Optional[str]] = mapped_column(String(30))
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
