from datetime import datetime
from typing import Optional
from sqlalchemy import String, Numeric, Integer, ForeignKey, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class Backtest(Base):
    __tablename__ = "backtests"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    strategy_id: Mapped[int] = mapped_column(Integer, ForeignKey("strategies.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_date: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    initial_capital: Mapped[float] = mapped_column(Numeric(20, 2), nullable=False)
    final_capital: Mapped[Optional[float]] = mapped_column(Numeric(20, 2))
    total_return_pct: Mapped[Optional[float]] = mapped_column(Numeric(10, 4))
    win_rate: Mapped[Optional[float]] = mapped_column(Numeric(10, 4))
    profit_factor: Mapped[Optional[float]] = mapped_column(Numeric(10, 4))
    max_drawdown_pct: Mapped[Optional[float]] = mapped_column(Numeric(10, 4))
    sharpe_ratio: Mapped[Optional[float]] = mapped_column(Numeric(10, 4))
    total_trades: Mapped[Optional[int]] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | running | done | failed
    result_json: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
