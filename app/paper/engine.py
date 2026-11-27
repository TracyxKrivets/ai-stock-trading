"""
Paper Trading Engine
====================
Simulates order execution without touching the real Toss Securities broker.

Responsibilities:
  - Maintain a paper portfolio (KRW 1,000,000 initial capital)
  - Apply realistic KR/US fees and slippage on every simulated fill
  - Enforce per-strategy capital allocation (day 20 %, swing 30 %, longterm 30 %)
  - Gate every order through the independent RiskManager
  - Persist all state: Portfolio, Position, Order, Execution, Trade rows in DB
  - Feed realized P&L back into risk_state for daily/weekly loss tracking

NEVER sends orders to the actual Toss broker.
"""
from __future__ import annotations

import structlog
from datetime import datetime, UTC
from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.order import Order
from app.models.portfolio import Portfolio
from app.models.position import Position
from app.models.trade import Execution, Trade
from app.risk.manager import RiskViolation, risk_manager
from app.risk.state import risk_state
from app.strategies.base import Signal

log = structlog.get_logger()

# ---------------------------------------------------------------------------
# Fee schedule (Korean market defaults)
# ---------------------------------------------------------------------------
FEE_RATE_BUY_KR = Decimal("0.00015")      # 0.015 %
FEE_RATE_SELL_KR = Decimal("0.00015")     # 0.015 %
TRANSACTION_TAX_KR = Decimal("0.0025")    # 0.25 % — only on KR sells
FEE_RATE_US = Decimal("0")               # US paper: commission-free
SLIPPAGE = Decimal("0.0003")             # 0.03 % per side (both markets)

# Max positions per strategy bucket
_STRATEGY_ALLOC = {
    "day": "paper_day_trading_pct",
    "swing": "paper_swing_pct",
    "longterm": "paper_longterm_pct",
}

PAPER_PORTFOLIO_NAME = "Paper Portfolio (KRW)"


class InsufficientFundsError(RiskViolation):
    def __init__(self, msg: str):
        super().__init__(msg, event_type="insufficient_cash", severity="warning")


class AllocationExceededError(RiskViolation):
    def __init__(self, msg: str):
        super().__init__(msg, event_type="allocation_exceeded", severity="warning")


class PositionNotFoundError(Exception):
    pass


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

class PaperTradingEngine:
    """Stateless coordinator — all mutable state lives in the DB and risk_state."""

    is_running: bool = False

    # --- Portfolio lifecycle ------------------------------------------------

    async def initialize_portfolio(self, db: AsyncSession) -> Portfolio:
        """Find the existing paper portfolio or create a fresh one."""
        result = await db.execute(
            select(Portfolio).where(Portfolio.is_paper == True, Portfolio.is_active == True).limit(1)
        )
        portfolio = result.scalar_one_or_none()
        if portfolio is None:
            portfolio = Portfolio(
                name=PAPER_PORTFOLIO_NAME,
                is_paper=True,
                currency="KRW",
                initial_capital=float(settings.paper_initial_capital_krw),
                cash_balance=float(settings.paper_initial_capital_krw),
                is_active=True,
            )
            db.add(portfolio)
            await db.commit()
            await db.refresh(portfolio)
            log.info(
                "Paper portfolio created",
                initial_capital=float(settings.paper_initial_capital_krw),
            )
        return portfolio

    async def get_portfolio(self, db: AsyncSession) -> Optional[Portfolio]:
        result = await db.execute(
            select(Portfolio).where(Portfolio.is_paper == True, Portfolio.is_active == True).limit(1)
        )
        return result.scalar_one_or_none()

    # --- Order submission ---------------------------------------------------

    async def submit_order(
        self,
        symbol: str,
        market: str,
        side: str,
        quantity: Decimal,
        current_price: Decimal,
        strategy_type: str = "manual",
        order_type: str = "market",
        limit_price: Optional[Decimal] = None,
        stop_loss: Optional[Decimal] = None,
        db: AsyncSession = None,
        skip_market_hours: bool = False,
    ) -> dict:
        """
        Full paper order pipeline:
          1. Load portfolio
          2. Build signal for risk gate
          3. Determine fill price (slippage)
          4. Check strategy allocation
          5. Check cash
          6. Apply fees
          7. Persist Order / Execution / Position / Trade
          8. Return order summary

        Raises RiskViolation (or subclasses) if any gate fails.
        Never touches the real broker.
        """
        portfolio = await self.get_portfolio(db)
        if portfolio is None:
            raise RiskViolation(
                "Paper portfolio not initialised. Call POST /paper/start first.",
                event_type="portfolio_missing",
                severity="warning",
            )

        symbol = symbol.upper()
        market = market.upper()
        side = side.lower()
        if side not in {"buy", "sell"}:
            raise ValueError(f"side must be 'buy' or 'sell', got '{side}'")

        # --- 1. Risk gate --------------------------------------------------
        signal = Signal(
            action=side,
            symbol=symbol,
            market=market,
            quantity=quantity,
            price=current_price if order_type == "market" else limit_price,
            reason="paper order",
            confidence=1.0,
            stop_loss=stop_loss,
            strategy_name=strategy_type,
        )
        capital = Decimal(str(portfolio.initial_capital))
        available_cash = Decimal(str(portfolio.cash_balance))

        await risk_manager.validate_order(
            signal=signal,
            capital=capital,
            available_cash=available_cash,
            price_timestamp=datetime.now(UTC),
            db=db,
            skip_market_hours=skip_market_hours,
        )

        # --- 2. Determine fill price ----------------------------------------
        if order_type == "limit":
            if limit_price is None:
                raise ValueError("limit_price required for limit orders")
            if side == "buy" and current_price > limit_price:
                return self._rejected(
                    portfolio.id, symbol, market, side, quantity, order_type,
                    strategy_type, f"Limit buy {limit_price:.2f} not reached (price {current_price:.2f})",
                )
            if side == "sell" and current_price < limit_price:
                return self._rejected(
                    portfolio.id, symbol, market, side, quantity, order_type,
                    strategy_type, f"Limit sell {limit_price:.2f} not reached (price {current_price:.2f})",
                )
            fill_price = limit_price
        else:
            # Market order: apply slippage
            if side == "buy":
                fill_price = current_price * (Decimal("1") + SLIPPAGE)
            else:
                fill_price = current_price * (Decimal("1") - SLIPPAGE)

        # --- 3. Calculate fees ----------------------------------------------
        if market == "KR":
            fee_rate = FEE_RATE_BUY_KR if side == "buy" else FEE_RATE_SELL_KR
            if side == "sell":
                fee_rate += TRANSACTION_TAX_KR
        else:
            fee_rate = FEE_RATE_US
        fee = fill_price * quantity * fee_rate
        gross_amount = fill_price * quantity

        # --- 4. Check strategy allocation (buy only) -----------------------
        if side == "buy":
            alloc_attr = _STRATEGY_ALLOC.get(strategy_type)
            if alloc_attr:
                max_alloc = capital * getattr(settings, alloc_attr)
                # Sum market value of existing positions for this strategy
                result = await db.execute(
                    select(Position).where(
                        Position.portfolio_id == portfolio.id,
                        Position.strategy_type == strategy_type,
                    )
                )
                existing = result.scalars().all()
                current_alloc = sum(
                    Decimal(str(p.current_price or p.avg_entry_price)) * Decimal(str(p.quantity))
                    for p in existing
                )
                if current_alloc + gross_amount > max_alloc:
                    raise AllocationExceededError(
                        f"Strategy '{strategy_type}' allocation limit: "
                        f"used {float(current_alloc):.0f} + order {float(gross_amount):.0f} "
                        f"> max {float(max_alloc):.0f}"
                    )

            # --- 5. Check available cash -----------------------------------
            total_cost = gross_amount + fee
            if total_cost > available_cash:
                raise InsufficientFundsError(
                    f"Need {float(total_cost):.2f} KRW, have {float(available_cash):.2f}"
                )

        # --- 6. Create Order row (filled) -----------------------------------
        order = Order(
            portfolio_id=portfolio.id,
            symbol=symbol,
            market=market,
            side=side,
            order_type=order_type,
            quantity=float(quantity),
            limit_price=float(limit_price) if limit_price else None,
            filled_quantity=float(quantity),
            avg_fill_price=float(fill_price),
            status="filled",
            is_paper=True,
            strategy_type=strategy_type,
        )
        db.add(order)
        await db.flush()  # get order.id

        # --- 7. Create Execution row ----------------------------------------
        execution = Execution(
            order_id=order.id,
            quantity=float(quantity),
            price=float(fill_price),
            fee=float(fee),
            slippage=float(gross_amount * SLIPPAGE),
        )
        db.add(execution)

        # --- 8. Update Position -------------------------------------------
        realized_pnl = Decimal("0")
        if side == "buy":
            await self._open_position(
                db, portfolio.id, symbol, market, quantity, fill_price,
                current_price, strategy_type,
            )
            # Deduct from cash
            new_cash = available_cash - gross_amount - fee
            portfolio.cash_balance = float(new_cash)
        else:
            realized_pnl = await self._close_position(
                db, portfolio.id, symbol, quantity, fill_price, fee,
            )
            # Add proceeds to cash
            proceeds = gross_amount - fee
            new_cash = available_cash + proceeds
            portfolio.cash_balance = float(new_cash)
            # Feed P&L into risk state for daily/weekly tracking
            risk_state.add_pnl(realized_pnl)

        await db.commit()

        log.info(
            "Paper order filled",
            symbol=symbol, side=side, qty=float(quantity),
            fill_price=float(fill_price), fee=float(fee),
            cash=float(portfolio.cash_balance),
        )

        return {
            "order_id": order.id,
            "status": "filled",
            "symbol": symbol,
            "market": market,
            "side": side,
            "quantity": float(quantity),
            "fill_price": float(fill_price),
            "gross_amount": float(gross_amount),
            "fee": float(fee),
            "realized_pnl": float(realized_pnl) if side == "sell" else None,
            "cash_balance": float(portfolio.cash_balance),
            "strategy_type": strategy_type,
        }

    # --- Position helpers --------------------------------------------------

    async def _open_position(
        self,
        db: AsyncSession,
        portfolio_id: int,
        symbol: str,
        market: str,
        quantity: Decimal,
        fill_price: Decimal,
        current_price: Decimal,
        strategy_type: str,
    ) -> None:
        result = await db.execute(
            select(Position).where(
                Position.portfolio_id == portfolio_id,
                Position.symbol == symbol,
                Position.market == market,
            )
        )
        position = result.scalar_one_or_none()

        if position is None:
            position = Position(
                portfolio_id=portfolio_id,
                symbol=symbol,
                market=market,
                quantity=float(quantity),
                avg_entry_price=float(fill_price),
                current_price=float(current_price),
                realized_pnl=0.0,
                strategy_type=strategy_type,
            )
            db.add(position)
        else:
            # Weighted-average entry price
            existing_qty = Decimal(str(position.quantity))
            existing_avg = Decimal(str(position.avg_entry_price))
            new_qty = existing_qty + quantity
            new_avg = (existing_avg * existing_qty + fill_price * quantity) / new_qty
            position.quantity = float(new_qty)
            position.avg_entry_price = float(new_avg)
            position.current_price = float(current_price)

        # Open Trade record
        trade = Trade(
            portfolio_id=portfolio_id,
            symbol=symbol,
            market=market,
            side="buy",
            quantity=float(quantity),
            entry_price=float(fill_price),
            is_paper=True,
            strategy_type=strategy_type,
        )
        db.add(trade)

    async def _close_position(
        self,
        db: AsyncSession,
        portfolio_id: int,
        symbol: str,
        quantity: Decimal,
        fill_price: Decimal,
        fee: Decimal,
    ) -> Decimal:
        result = await db.execute(
            select(Position).where(
                Position.portfolio_id == portfolio_id,
                Position.symbol == symbol,
            )
        )
        position = result.scalar_one_or_none()
        if position is None:
            raise PositionNotFoundError(f"No open position for {symbol}")

        existing_qty = Decimal(str(position.quantity))
        close_qty = min(quantity, existing_qty)
        avg_entry = Decimal(str(position.avg_entry_price))

        realized_pnl = (fill_price - avg_entry) * close_qty - fee

        if existing_qty - close_qty <= Decimal("0.0001"):
            # Full close — delete position
            await db.delete(position)
        else:
            position.quantity = float(existing_qty - close_qty)

        # Close open Trade (most recent buy for this symbol)
        trade_result = await db.execute(
            select(Trade).where(
                Trade.portfolio_id == portfolio_id,
                Trade.symbol == symbol,
                Trade.side == "buy",
                Trade.closed_at.is_(None),
            ).order_by(Trade.opened_at.desc()).limit(1)
        )
        trade = trade_result.scalar_one_or_none()
        if trade:
            trade.exit_price = float(fill_price)
            trade.realized_pnl = float(realized_pnl)
            trade.closed_at = datetime.now(UTC)

        # Accumulate realized P&L on position row (for reference)
        if position.id is not None:  # may have been deleted above
            pass  # position already removed; pnl is returned to caller

        return realized_pnl

    # --- Force-close -------------------------------------------------------

    async def close_position(
        self,
        symbol: str,
        current_price: Decimal,
        db: AsyncSession,
        skip_market_hours: bool = False,
    ) -> dict:
        """Close ALL open quantity for symbol at current_price."""
        portfolio = await self.get_portfolio(db)
        if portfolio is None:
            raise RiskViolation("Paper portfolio not initialised", event_type="portfolio_missing")

        result = await db.execute(
            select(Position).where(
                Position.portfolio_id == portfolio.id,
                Position.symbol == symbol.upper(),
            )
        )
        position = result.scalar_one_or_none()
        if position is None:
            raise PositionNotFoundError(f"No open position for {symbol}")

        quantity = Decimal(str(position.quantity))
        return await self.submit_order(
            symbol=symbol,
            market=position.market,
            side="sell",
            quantity=quantity,
            current_price=current_price,
            strategy_type=position.strategy_type or "manual",
            db=db,
            skip_market_hours=skip_market_hours,
        )

    # --- Status snapshot ---------------------------------------------------

    async def get_status(self, db: AsyncSession) -> dict:
        portfolio = await self.get_portfolio(db)
        if portfolio is None:
            return {
                "is_running": self.is_running,
                "portfolio": None,
                "positions": [],
                "recent_orders": [],
                "pnl": {"daily": 0.0, "weekly": 0.0},
            }

        # Positions
        pos_result = await db.execute(
            select(Position).where(Position.portfolio_id == portfolio.id)
        )
        positions = pos_result.scalars().all()
        total_market_value = sum(p.market_value for p in positions)
        total_unrealized = sum(p.unrealized_pnl for p in positions)

        # Recent orders (last 10)
        ord_result = await db.execute(
            select(Order)
            .where(Order.portfolio_id == portfolio.id)
            .order_by(Order.created_at.desc())
            .limit(10)
        )
        orders = ord_result.scalars().all()

        return {
            "is_running": self.is_running,
            "portfolio": {
                "id": portfolio.id,
                "name": portfolio.name,
                "initial_capital": float(portfolio.initial_capital),
                "cash_balance": float(portfolio.cash_balance),
                "market_value": total_market_value,
                "total_value": float(portfolio.cash_balance) + total_market_value,
                "total_return_pct": round(
                    (float(portfolio.cash_balance) + total_market_value - float(portfolio.initial_capital))
                    / float(portfolio.initial_capital) * 100,
                    4,
                ),
                "unrealized_pnl": total_unrealized,
            },
            "positions": [
                {
                    "symbol": p.symbol,
                    "market": p.market,
                    "quantity": float(p.quantity),
                    "avg_entry_price": float(p.avg_entry_price),
                    "current_price": float(p.current_price) if p.current_price else None,
                    "unrealized_pnl": p.unrealized_pnl,
                    "market_value": p.market_value,
                    "strategy_type": p.strategy_type,
                }
                for p in positions
            ],
            "recent_orders": [
                {
                    "id": o.id,
                    "symbol": o.symbol,
                    "side": o.side,
                    "quantity": float(o.quantity),
                    "avg_fill_price": float(o.avg_fill_price) if o.avg_fill_price else None,
                    "status": o.status,
                    "strategy_type": o.strategy_type,
                    "created_at": o.created_at.isoformat(),
                }
                for o in orders
            ],
            "pnl": {
                "daily": float(risk_state.get_daily_pnl()),
                "weekly": float(risk_state.get_weekly_pnl()),
            },
            "allocation": {
                "day_trading": f"{float(settings.paper_day_trading_pct)*100:.0f}%",
                "swing": f"{float(settings.paper_swing_pct)*100:.0f}%",
                "long_term": f"{float(settings.paper_longterm_pct)*100:.0f}%",
                "cash_reserve": f"{float(settings.paper_cash_reserve_pct)*100:.0f}%",
            },
        }

    # --- Helpers -----------------------------------------------------------

    @staticmethod
    def _rejected(
        portfolio_id: int,
        symbol: str, market: str, side: str,
        quantity: Decimal, order_type: str,
        strategy_type: str, reason: str,
    ) -> dict:
        return {
            "order_id": None,
            "status": "rejected",
            "symbol": symbol,
            "market": market,
            "side": side,
            "quantity": float(quantity),
            "fill_price": None,
            "gross_amount": None,
            "fee": None,
            "realized_pnl": None,
            "cash_balance": None,
            "strategy_type": strategy_type,
            "reject_reason": reason,
        }


# Global singleton
paper_engine = PaperTradingEngine()
