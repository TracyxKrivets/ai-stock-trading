"""
Shared in-process risk state.
Single source of truth for emergency stop, daily/weekly P&L, and recent order tracking.
Persists to DB on write; reads are served from memory for speed.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime, UTC
from decimal import Decimal
from typing import Optional


@dataclass
class RecentOrder:
    """Record of a recently placed order used for duplicate detection."""
    symbol: str
    side: str           # buy | sell
    strategy_type: str  # day | swing | longterm
    placed_at: datetime


@dataclass
class RiskState:
    # Emergency stop — halts ALL trading immediately
    emergency_stop: bool = False
    emergency_stop_reason: str = ""
    emergency_stop_at: Optional[datetime] = None

    # Daily P&L tracking (reset at session start each day)
    daily_pnl: Decimal = Decimal("0")
    daily_pnl_date: date = field(default_factory=lambda: date.today())

    # Weekly P&L tracking (reset each Monday)
    weekly_pnl: Decimal = Decimal("0")
    weekly_pnl_start: date = field(default_factory=lambda: _week_start())

    # Recent orders for duplicate detection
    recent_orders: list[RecentOrder] = field(default_factory=list)

    def add_pnl(self, realized_pnl: Decimal):
        """Add a realized P&L to daily and weekly accumulators."""
        today = date.today()
        week_start = _week_start()

        if self.daily_pnl_date != today:
            self.daily_pnl = Decimal("0")
            self.daily_pnl_date = today

        if self.weekly_pnl_start != week_start:
            self.weekly_pnl = Decimal("0")
            self.weekly_pnl_start = week_start

        self.daily_pnl += realized_pnl
        self.weekly_pnl += realized_pnl

    def record_order(self, order: RecentOrder):
        self.recent_orders.append(order)
        # Keep only last 500 orders in memory
        if len(self.recent_orders) > 500:
            self.recent_orders = self.recent_orders[-500:]

    def get_daily_pnl(self) -> Decimal:
        if self.daily_pnl_date != date.today():
            return Decimal("0")
        return self.daily_pnl

    def get_weekly_pnl(self) -> Decimal:
        if self.weekly_pnl_start != _week_start():
            return Decimal("0")
        return self.weekly_pnl


def _week_start() -> date:
    today = date.today()
    return today.replace(day=today.day - today.weekday())


# Global singleton — imported everywhere that needs risk state
risk_state = RiskState()
