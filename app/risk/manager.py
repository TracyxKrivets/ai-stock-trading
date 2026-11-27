"""
Risk Manager — independent module. No AI model or strategy can override its decisions.

Pre-order validation pipeline (run in this order):
  1. Emergency stop — halts everything immediately
  2. Paper mode guard — real-money execution is always blocked
  3. Leverage / margin disabled
  4. Market hours — only trade when the market is open
  5. Cash balance — enough cash to open the position
  6. Duplicate order — same symbol/side/strategy within cooldown window
  7. Daily loss limit — 1.5% of capital
  8. Weekly loss limit — 4% of capital
  9. Data freshness — price data not stale
 10. Position sizing — returns max safe quantity

Persist every violation as a RiskEvent row in the database.
"""
from __future__ import annotations

import structlog
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.risk_event import RiskEvent
from app.risk.state import RiskState, RecentOrder, risk_state
from app.strategies.base import Signal

log = structlog.get_logger()

# How long to block re-entry for the same symbol+side+strategy
DUPLICATE_ORDER_WINDOW_SECONDS = 60

# Price data older than this is considered stale
DATA_FRESHNESS_SECONDS = 300


class RiskViolation(Exception):
    def __init__(self, reason: str, event_type: str = "risk_violation", severity: str = "warning"):
        self.reason = reason
        self.event_type = event_type
        self.severity = severity
        super().__init__(f"RISK VIOLATION: {reason}")


# ---------------------------------------------------------------------------
# DB persistence helper
# ---------------------------------------------------------------------------

async def _persist_event(
    db: Optional[AsyncSession],
    event_type: str,
    severity: str,
    description: str,
    threshold_value: Optional[float] = None,
    actual_value: Optional[float] = None,
    action_taken: Optional[str] = None,
) -> None:
    if db is None:
        return
    try:
        event = RiskEvent(
            event_type=event_type,
            severity=severity,
            description=description,
            threshold_value=threshold_value,
            actual_value=actual_value,
            action_taken=action_taken,
        )
        db.add(event)
        await db.commit()
    except Exception:
        log.exception("Failed to persist risk event", event_type=event_type)


# ---------------------------------------------------------------------------
# Individual check functions (stateless — take explicit args)
# ---------------------------------------------------------------------------

def check_emergency_stop(state: RiskState) -> None:
    if state.emergency_stop:
        raise RiskViolation(
            f"Emergency stop active: {state.emergency_stop_reason}",
            event_type="emergency_stop",
            severity="critical",
        )


def check_paper_mode() -> None:
    if not settings.paper_trading_enabled:
        raise RiskViolation(
            "Paper trading is disabled — live execution blocked",
            event_type="live_execution_blocked",
            severity="critical",
        )
    if settings.toss_real_money_enabled:
        raise RiskViolation(
            "Real-money execution is not permitted",
            event_type="live_execution_blocked",
            severity="critical",
        )


def check_leverage_margin() -> None:
    if settings.leverage_enabled:
        raise RiskViolation("Leverage is disabled", event_type="leverage_blocked", severity="critical")
    if settings.margin_enabled:
        raise RiskViolation("Margin trading is disabled", event_type="margin_blocked", severity="critical")


def check_market_hours(market: str) -> None:
    """Block orders when the target market is closed."""
    # Import here to avoid circular imports
    from app.services.market_data import is_kr_market_open, is_us_market_open

    market_upper = market.upper()
    if market_upper == "KR" and not is_kr_market_open():
        raise RiskViolation(
            "Korean market is closed",
            event_type="market_closed",
            severity="info",
        )
    if market_upper == "US" and not is_us_market_open():
        raise RiskViolation(
            "US market is closed",
            event_type="market_closed",
            severity="info",
        )


def check_cash_balance(available_cash: Decimal, required_cash: Decimal) -> None:
    if available_cash < required_cash:
        raise RiskViolation(
            f"Insufficient cash: need {required_cash:.2f}, have {available_cash:.2f}",
            event_type="insufficient_cash",
            severity="warning",
        )


def check_duplicate_order(state: RiskState, symbol: str, side: str, strategy_type: str) -> None:
    cutoff = datetime.now(UTC) - timedelta(seconds=DUPLICATE_ORDER_WINDOW_SECONDS)
    for order in reversed(state.recent_orders):
        if order.placed_at < cutoff:
            break
        if (
            order.symbol == symbol.upper()
            and order.side == side
            and order.strategy_type == strategy_type
        ):
            raise RiskViolation(
                f"Duplicate order blocked: {symbol} {side} ({strategy_type}) placed within {DUPLICATE_ORDER_WINDOW_SECONDS}s",
                event_type="duplicate_order",
                severity="warning",
            )


def check_daily_loss(capital: Decimal, daily_pnl: Decimal) -> None:
    if daily_pnl < 0:
        loss_pct = abs(daily_pnl) / capital
        limit = settings.max_daily_loss_pct
        if loss_pct >= limit:
            raise RiskViolation(
                f"Daily loss limit reached: {float(loss_pct)*100:.2f}% >= {float(limit)*100:.1f}%",
                event_type="daily_loss_limit",
                severity="critical",
                # actual / threshold stored separately via caller
            )


def check_weekly_loss(capital: Decimal, weekly_pnl: Decimal) -> None:
    if weekly_pnl < 0:
        loss_pct = abs(weekly_pnl) / capital
        limit = settings.max_weekly_loss_pct
        if loss_pct >= limit:
            raise RiskViolation(
                f"Weekly loss limit reached: {float(loss_pct)*100:.2f}% >= {float(limit)*100:.1f}%",
                event_type="weekly_loss_limit",
                severity="critical",
            )


def check_data_freshness(price_timestamp: Optional[datetime]) -> None:
    if price_timestamp is None:
        raise RiskViolation(
            "No price data available",
            event_type="stale_data",
            severity="warning",
        )
    age = (datetime.now(UTC) - price_timestamp).total_seconds()
    if age > DATA_FRESHNESS_SECONDS:
        raise RiskViolation(
            f"Price data stale: {age:.0f}s old (limit {DATA_FRESHNESS_SECONDS}s)",
            event_type="stale_data",
            severity="warning",
        )


def calculate_position_size(
    capital: Decimal,
    entry_price: Decimal,
    stop_loss: Decimal,
    risk_pct: Optional[Decimal] = None,
) -> Decimal:
    """
    Returns maximum safe quantity using fixed-fractional position sizing.

    quantity = (capital × risk_pct) / (entry_price − stop_loss)
    """
    if entry_price <= Decimal("0") or stop_loss <= Decimal("0"):
        raise RiskViolation("Entry price and stop loss must be positive")
    if stop_loss >= entry_price:
        raise RiskViolation("Stop loss must be below entry price for long positions")

    rpt = risk_pct if risk_pct is not None else settings.risk_per_trade_pct
    risk_amount = capital * rpt
    risk_per_share = entry_price - stop_loss
    return (risk_amount / risk_per_share).quantize(Decimal("0.0001"))


# ---------------------------------------------------------------------------
# Main RiskManager class
# ---------------------------------------------------------------------------

class RiskManager:
    """
    Runs the full pre-order validation pipeline.
    Cannot be overridden by any strategy or AI model.
    """

    async def validate_order(
        self,
        signal: Signal,
        capital: Decimal,
        available_cash: Decimal,
        price_timestamp: Optional[datetime] = None,
        db: Optional[AsyncSession] = None,
        skip_market_hours: bool = False,
    ) -> Decimal:
        """
        Validate a proposed order against all risk rules.

        Returns the safe position size (quantity) on success.
        Raises RiskViolation on any rule breach (also persists a RiskEvent).

        skip_market_hours: set True in tests / backtesting to bypass hours check.
        """
        state = risk_state

        checks = [
            ("emergency_stop", lambda: check_emergency_stop(state)),
            ("paper_mode", lambda: check_paper_mode()),
            ("leverage_margin", lambda: check_leverage_margin()),
        ]

        if not skip_market_hours:
            checks.append(("market_hours", lambda: check_market_hours(signal.market)))

        # We need entry price to compute required cash — skip cash/duplicate/loss checks
        # for sell signals (reducing position, freeing cash)
        if signal.action == "buy":
            entry_price = signal.price if signal.price else Decimal("0")
            # Only check balance if we have a concrete price
            if entry_price > Decimal("0") and signal.stop_loss:
                safe_qty = calculate_position_size(capital, entry_price, signal.stop_loss)
                required_cash = entry_price * safe_qty
                checks.append(("cash_balance", lambda rc=required_cash: check_cash_balance(available_cash, rc)))

            checks.append((
                "duplicate_order",
                lambda: check_duplicate_order(
                    state, signal.symbol, signal.action, signal.strategy_name or "unknown"
                ),
            ))

        checks.extend([
            ("daily_loss", lambda: check_daily_loss(capital, state.get_daily_pnl())),
            ("weekly_loss", lambda: check_weekly_loss(capital, state.get_weekly_pnl())),
            ("data_freshness", lambda: check_data_freshness(price_timestamp)),
        ])

        for check_name, fn in checks:
            try:
                fn()
            except RiskViolation as exc:
                log.warning("Risk check failed", check=check_name, reason=exc.reason)
                await _persist_event(
                    db,
                    event_type=exc.event_type,
                    severity=exc.severity,
                    description=exc.reason,
                    action_taken=f"Order blocked: {signal.symbol} {signal.action}",
                )
                raise

        # Determine safe quantity
        if (
            signal.action == "buy"
            and signal.price
            and signal.stop_loss
            and signal.price > Decimal("0")
        ):
            qty = calculate_position_size(capital, signal.price, signal.stop_loss)
        else:
            qty = signal.quantity

        # Record the order in recent-orders list for duplicate detection
        state.record_order(RecentOrder(
            symbol=signal.symbol.upper(),
            side=signal.action,
            strategy_type=signal.strategy_name or "unknown",
            placed_at=datetime.now(UTC),
        ))

        log.info(
            "Risk checks passed",
            symbol=signal.symbol,
            action=signal.action,
            safe_qty=float(qty),
        )
        return qty

    async def trigger_emergency_stop(self, reason: str, db: Optional[AsyncSession] = None) -> None:
        """Activate the emergency stop — blocks all subsequent orders."""
        risk_state.emergency_stop = True
        risk_state.emergency_stop_reason = reason
        risk_state.emergency_stop_at = datetime.now(UTC)
        log.critical("EMERGENCY STOP TRIGGERED", reason=reason)
        await _persist_event(
            db,
            event_type="emergency_stop",
            severity="critical",
            description=f"Emergency stop triggered: {reason}",
            action_taken="All trading halted",
        )

    async def reset_emergency_stop(self, db: Optional[AsyncSession] = None) -> None:
        """Clear the emergency stop — allows trading to resume."""
        risk_state.emergency_stop = False
        reason = risk_state.emergency_stop_reason
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None
        log.warning("Emergency stop reset", previous_reason=reason)
        await _persist_event(
            db,
            event_type="emergency_stop_reset",
            severity="info",
            description=f"Emergency stop cleared (was: {reason})",
            action_taken="Trading resumed",
        )

    def get_status(self) -> dict:
        """Return current risk state snapshot (no DB query needed)."""
        state = risk_state
        return {
            "emergency_stop": state.emergency_stop,
            "emergency_stop_reason": state.emergency_stop_reason,
            "emergency_stop_at": state.emergency_stop_at.isoformat() if state.emergency_stop_at else None,
            "daily_pnl": float(state.get_daily_pnl()),
            "weekly_pnl": float(state.get_weekly_pnl()),
            "recent_order_count": len(state.recent_orders),
            "limits": {
                "risk_per_trade_pct": float(settings.risk_per_trade_pct),
                "max_daily_loss_pct": float(settings.max_daily_loss_pct),
                "max_weekly_loss_pct": float(settings.max_weekly_loss_pct),
                "leverage_enabled": settings.leverage_enabled,
                "margin_enabled": settings.margin_enabled,
                "paper_trading_enabled": settings.paper_trading_enabled,
                "toss_real_money_enabled": settings.toss_real_money_enabled,
            },
        }


# Global singleton
risk_manager = RiskManager()
