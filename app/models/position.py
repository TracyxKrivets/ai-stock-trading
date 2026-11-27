from datetime import datetime
from typing import Optional
from sqlalchemy import String, Numeric, Integer, ForeignKey, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class Position(Base):
    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(Integer, ForeignKey("portfolios.id"), nullable=False)
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    market: Mapped[str] = mapped_column(String(10), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False, default=0)
    avg_entry_price: Mapped[float] = mapped_column(Numeric(20, 6), nullable=False)
    current_price: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    realized_pnl: Mapped[float] = mapped_column(Numeric(20, 6), default=0)
    strategy_type: Mapped[Optional[str]] = mapped_column(String(30))
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    @property
    def unrealized_pnl(self) -> float:
        if self.current_price is None:
            return 0.0
        return float((self.current_price - self.avg_entry_price) * self.quantity)

    @property
    def market_value(self) -> float:
        price = self.current_price or self.avg_entry_price
        return float(price * self.quantity)
