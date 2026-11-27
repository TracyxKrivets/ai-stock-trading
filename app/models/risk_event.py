from datetime import datetime
from typing import Optional
from sqlalchemy import String, Numeric, Integer, ForeignKey, DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class RiskEvent(Base):
    __tablename__ = "risk_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    portfolio_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("portfolios.id"))
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)  # daily_loss | weekly_loss | emergency_stop
    severity: Mapped[str] = mapped_column(String(10), nullable=False)    # info | warning | critical
    description: Mapped[str] = mapped_column(Text, nullable=False)
    threshold_value: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    actual_value: Mapped[Optional[float]] = mapped_column(Numeric(20, 6))
    action_taken: Mapped[Optional[str]] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
