from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.paper.engine import (
    paper_engine,
    PositionNotFoundError,
)
from app.risk.manager import RiskViolation
from app.services.market_data import get_candles
from app.strategies.engine import _strategies

router = APIRouter()

_VALID_SIDES = {"buy", "sell"}
_VALID_ORDER_TYPES = {"market", "limit"}


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class OrderRequest(BaseModel):
    symbol: str
    market: str = Field("KR", description="KR or US")
    side: str = Field(..., description="buy | sell")
    quantity: float = Field(..., gt=0)
    current_price: float = Field(..., gt=0, description="Latest market price (used for market orders)")
    strategy_type: str = Field("manual", description="day | swing | longterm | manual")
    order_type: str = Field("market", description="market | limit")
    limit_price: Optional[float] = Field(None, gt=0)
    stop_loss: Optional[float] = Field(None, gt=0)
    skip_market_hours: bool = Field(False, description="Bypass market-hours check (for testing / off-hours)")


class RunStrategiesRequest(BaseModel):
    watchlist: list[str] = Field(..., min_length=1, description="Symbols to analyse")
    market: str = Field("KR", description="KR or US")
    strategy_types: list[str] = Field(
        default=["day", "swing", "longterm"],
        description="Which strategy types to run",
    )
    skip_market_hours: bool = Field(False)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/paper/start", tags=["Paper Trading"])
async def start_paper_trading(db: AsyncSession = Depends(get_db)):
    """
    Initialise the paper portfolio (creates it if absent) and mark the engine as running.
    Initial capital: KRW 1,000,000.
    """
    if not settings.paper_trading_enabled:
        raise HTTPException(
            status_code=400,
            detail="Paper trading is disabled. Set PAPER_TRADING_ENABLED=true in .env",
        )
    portfolio = await paper_engine.initialize_portfolio(db)
    paper_engine.is_running = True
    return {
        "status": "started",
        "portfolio_id": portfolio.id,
        "initial_capital": float(portfolio.initial_capital),
        "cash_balance": float(portfolio.cash_balance),
        "allocation": {
            "day_trading": f"{float(settings.paper_day_trading_pct)*100:.0f}%",
            "swing": f"{float(settings.paper_swing_pct)*100:.0f}%",
            "long_term": f"{float(settings.paper_longterm_pct)*100:.0f}%",
            "cash_reserve": f"{float(settings.paper_cash_reserve_pct)*100:.0f}%",
        },
    }


@router.post("/paper/stop", tags=["Paper Trading"])
async def stop_paper_trading():
    """Mark the paper engine as stopped (does not close positions)."""
    paper_engine.is_running = False
    return {"status": "stopped", "message": "Paper trading engine stopped. Positions remain open."}


@router.get("/paper/status", tags=["Paper Trading"])
async def get_paper_status(db: AsyncSession = Depends(get_db)):
    """
    Full portfolio snapshot: cash, positions (with unrealised P&L),
    recent orders, and daily/weekly P&L from the risk state.
    """
    return await paper_engine.get_status(db)


@router.post("/paper/order", tags=["Paper Trading"])
async def submit_paper_order(request: OrderRequest, db: AsyncSession = Depends(get_db)):
    """
    Submit a paper market or limit order.

    The order goes through the full risk pipeline (emergency stop, duplicate check,
    daily/weekly loss limits, cash check, strategy allocation).
    Set skip_market_hours=true to place orders outside trading hours.
    """
    if request.side not in _VALID_SIDES:
        raise HTTPException(status_code=400, detail=f"side must be: {sorted(_VALID_SIDES)}")
    if request.order_type not in _VALID_ORDER_TYPES:
        raise HTTPException(status_code=400, detail=f"order_type must be: {sorted(_VALID_ORDER_TYPES)}")
    if request.order_type == "limit" and request.limit_price is None:
        raise HTTPException(status_code=400, detail="limit_price required for limit orders")

    try:
        result = await paper_engine.submit_order(
            symbol=request.symbol,
            market=request.market,
            side=request.side,
            quantity=Decimal(str(request.quantity)),
            current_price=Decimal(str(request.current_price)),
            strategy_type=request.strategy_type,
            order_type=request.order_type,
            limit_price=Decimal(str(request.limit_price)) if request.limit_price else None,
            stop_loss=Decimal(str(request.stop_loss)) if request.stop_loss else None,
            db=db,
            skip_market_hours=request.skip_market_hours,
        )
    except RiskViolation as exc:
        raise HTTPException(status_code=400, detail=exc.reason)
    except PositionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return result


@router.post("/paper/close/{symbol}", tags=["Paper Trading"])
async def close_position(
    symbol: str,
    current_price: float = Query(..., gt=0, description="Current market price for the closing fill"),
    skip_market_hours: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    """Force-close the entire open position for a symbol at current_price."""
    try:
        result = await paper_engine.close_position(
            symbol=symbol,
            current_price=Decimal(str(current_price)),
            db=db,
            skip_market_hours=skip_market_hours,
        )
    except RiskViolation as exc:
        raise HTTPException(status_code=400, detail=exc.reason)
    except PositionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return result


@router.post("/paper/run-strategies", tags=["Paper Trading"])
async def run_strategies_on_watchlist(
    request: RunStrategiesRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Run selected strategies on a watchlist and auto-submit actionable signals.

    For each symbol, fetches candles from the market data service (requires Toss API keys).
    Signals that pass the risk gate are submitted as paper orders automatically.

    Returns a per-symbol summary of signals and any orders placed.
    """
    if not paper_engine.is_running:
        raise HTTPException(
            status_code=400,
            detail="Paper engine is not running. Call POST /paper/start first.",
        )

    summary = []
    for symbol in request.watchlist:
        symbol_upper = symbol.upper()
        symbol_result = {"symbol": symbol_upper, "signals": [], "orders": [], "errors": []}

        for strategy_type in request.strategy_types:
            strategy = _strategies.get(strategy_type.lower())
            if strategy is None:
                symbol_result["errors"].append(f"Unknown strategy '{strategy_type}'")
                continue

            # Determine interval and candle count
            interval = "1m" if strategy_type == "day" else "1d"
            count = strategy.MIN_CANDLES + 50

            # Fetch candles
            try:
                candles = await get_candles(
                    symbol=symbol_upper,
                    interval=interval,
                    count=count,
                    db=db,
                )
            except Exception as exc:
                symbol_result["errors"].append(
                    f"Could not fetch {interval} candles for {symbol_upper}: {exc}"
                )
                continue

            if len(candles) < strategy.MIN_CANDLES:
                symbol_result["errors"].append(
                    f"Insufficient candle data for {strategy_type}: "
                    f"need {strategy.MIN_CANDLES}, got {len(candles)}"
                )
                continue

            # Analyse
            try:
                signal = await strategy.analyze(symbol_upper, request.market.upper(), candles)
            except Exception as exc:
                symbol_result["errors"].append(f"Strategy error ({strategy_type}): {exc}")
                continue

            sig_summary = {
                "strategy": strategy_type,
                "action": signal.action,
                "confidence": signal.confidence,
                "reason": signal.reason,
            }
            symbol_result["signals"].append(sig_summary)

            if not signal.is_actionable():
                continue

            # Submit order
            current_price = Decimal(str(candles[-1]["close"]))
            try:
                order_result = await paper_engine.submit_order(
                    symbol=symbol_upper,
                    market=request.market.upper(),
                    side=signal.action,
                    quantity=signal.quantity if signal.quantity > Decimal("0") else Decimal("1"),
                    current_price=current_price,
                    strategy_type=strategy_type,
                    stop_loss=signal.stop_loss,
                    db=db,
                    skip_market_hours=request.skip_market_hours,
                )
                symbol_result["orders"].append(order_result)
            except RiskViolation as exc:
                symbol_result["errors"].append(f"Order blocked ({strategy_type}): {exc.reason}")
            except Exception as exc:
                symbol_result["errors"].append(f"Order error ({strategy_type}): {exc}")

        summary.append(symbol_result)

    return {
        "symbols_processed": len(request.watchlist),
        "results": summary,
    }
