import json
from datetime import datetime, UTC
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.backtesting.engine import backtest_engine, BacktestResult
from app.database import get_db
from app.models.backtest import Backtest
from app.models.strategy import Strategy
from app.strategies.engine import _strategies  # in-memory strategy registry

router = APIRouter()

_VALID_STRATEGY_TYPES = {"day", "swing", "longterm"}


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class CandleIn(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


class RunBacktestRequest(BaseModel):
    strategy_type: str = Field(..., description="day | swing | longterm")
    symbol: str = Field(..., description="e.g. 005930 or AAPL")
    market: str = Field("KR", description="KR or US")
    initial_capital: float = Field(1_000_000.0, gt=0)
    commission_pct: float = Field(0.0, ge=0, le=0.05, description="Per-leg commission (e.g. 0.0005 = 0.05 %)")
    candles: list[CandleIn] = Field(..., min_length=1, description="OHLCV candles, oldest first")


def _result_to_dict(result: BacktestResult) -> dict:
    return {
        "symbol": result.symbol,
        "market": result.market,
        "strategy_name": result.strategy_name,
        "initial_capital": float(result.initial_capital),
        "final_capital": float(result.final_capital),
        "total_return_pct": round(result.total_return_pct, 4),
        "n_trades": result.n_trades,
        "n_winning": result.n_winning,
        "n_losing": result.n_losing,
        "win_rate": round(result.win_rate, 4),
        "avg_win_pct": round(result.avg_win_pct, 4),
        "avg_loss_pct": round(result.avg_loss_pct, 4),
        "profit_factor": round(result.profit_factor, 4) if result.profit_factor != float("inf") else None,
        "max_drawdown_pct": round(result.max_drawdown_pct, 4),
        "sharpe_ratio": round(result.sharpe_ratio, 4),
        "sortino_ratio": round(result.sortino_ratio, 4),
        "equity_curve": [round(v, 2) for v in result.equity_curve],
        "trades": [
            {
                "entry_bar": t.entry_bar_idx,
                "exit_bar": t.exit_bar_idx,
                "entry_price": float(t.entry_price),
                "exit_price": float(t.exit_price),
                "quantity": float(t.quantity),
                "stop_loss": float(t.stop_loss) if t.stop_loss else None,
                "pnl": float(t.pnl),
                "pnl_pct": round(t.pnl_pct * 100, 4),
                "exit_reason": t.exit_reason,
            }
            for t in result.trades
        ],
    }


async def _get_or_create_strategy_row(strategy_type: str, db: AsyncSession) -> Strategy:
    """Find the matching Strategy DB row, creating it if absent."""
    name_map = {
        "day": "Day Trading (EMA + MACD + VWAP)",
        "swing": "Swing Trading (Multi-EMA + ADX)",
        "longterm": "Long-Term Investing (Trend + Fundamentals)",
    }
    result = await db.execute(
        select(Strategy).where(Strategy.strategy_type == strategy_type).limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        row = Strategy(
            name=name_map.get(strategy_type, strategy_type),
            strategy_type=strategy_type,
            is_paper_only=True,
        )
        db.add(row)
        await db.flush()
    return row


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/backtests/run", tags=["Backtesting"])
async def run_backtest(request: RunBacktestRequest, db: AsyncSession = Depends(get_db)):
    """
    Run a backtest synchronously on the supplied candles.

    Provide at least MIN_CANDLES + 1 candles for the chosen strategy:
      day      → ≥ 51 candles (1 m interval)
      swing    → ≥ 221 candles (1 d interval)
      longterm → ≥ 251 candles (1 d interval)

    Returns full performance metrics and a per-trade breakdown.
    """
    stype = request.strategy_type.lower()
    if stype not in _VALID_STRATEGY_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"strategy_type must be one of: {sorted(_VALID_STRATEGY_TYPES)}",
        )

    strategy = _strategies.get(stype)
    if strategy is None:
        raise HTTPException(status_code=404, detail=f"Strategy '{stype}' not registered")

    candles = [c.model_dump() for c in request.candles]

    min_bars = strategy.MIN_CANDLES
    if len(candles) <= min_bars:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Need more than {min_bars} candles for strategy '{stype}', "
                f"got {len(candles)}"
            ),
        )

    try:
        result = await backtest_engine.run(
            strategy=strategy,
            symbol=request.symbol.upper(),
            market=request.market.upper(),
            candles=candles,
            initial_capital=Decimal(str(request.initial_capital)),
            commission_pct=Decimal(str(request.commission_pct)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Persist to DB
    strategy_row = await _get_or_create_strategy_row(stype, db)
    result_dict = _result_to_dict(result)

    bt = Backtest(
        strategy_id=strategy_row.id,
        symbol=request.symbol.upper(),
        timeframe="1d" if stype in {"swing", "longterm"} else "1m",
        start_date=request.candles[0].timestamp,
        end_date=request.candles[-1].timestamp,
        initial_capital=float(request.initial_capital),
        final_capital=float(result.final_capital),
        total_return_pct=result.total_return_pct,
        win_rate=result.win_rate,
        profit_factor=result.profit_factor if result.profit_factor != float("inf") else None,
        max_drawdown_pct=result.max_drawdown_pct,
        sharpe_ratio=result.sharpe_ratio,
        total_trades=result.n_trades,
        status="done",
        result_json=json.dumps(result_dict),
        completed_at=datetime.now(UTC),
    )
    db.add(bt)
    await db.commit()
    await db.refresh(bt)

    return {"backtest_id": bt.id, **result_dict}


@router.get("/backtests", tags=["Backtesting"])
async def list_backtests(db: AsyncSession = Depends(get_db)):
    """List the 20 most recent backtests (summary only — no trade list)."""
    result = await db.execute(
        select(Backtest).order_by(Backtest.created_at.desc()).limit(20)
    )
    backtests = result.scalars().all()
    return {
        "count": len(backtests),
        "backtests": [
            {
                "id": b.id,
                "strategy_id": b.strategy_id,
                "symbol": b.symbol,
                "timeframe": b.timeframe,
                "status": b.status,
                "initial_capital": float(b.initial_capital),
                "final_capital": float(b.final_capital) if b.final_capital else None,
                "total_return_pct": float(b.total_return_pct) if b.total_return_pct is not None else None,
                "win_rate": float(b.win_rate) if b.win_rate is not None else None,
                "sharpe_ratio": float(b.sharpe_ratio) if b.sharpe_ratio is not None else None,
                "max_drawdown_pct": float(b.max_drawdown_pct) if b.max_drawdown_pct is not None else None,
                "total_trades": b.total_trades,
                "created_at": b.created_at.isoformat(),
            }
            for b in backtests
        ],
    }


@router.get("/backtests/{backtest_id}", tags=["Backtesting"])
async def get_backtest(backtest_id: int, db: AsyncSession = Depends(get_db)):
    """Get a specific backtest by ID with full trade list and equity curve."""
    result = await db.execute(select(Backtest).where(Backtest.id == backtest_id))
    bt = result.scalar_one_or_none()
    if bt is None:
        raise HTTPException(status_code=404, detail=f"Backtest {backtest_id} not found")

    summary = {
        "id": bt.id,
        "strategy_id": bt.strategy_id,
        "symbol": bt.symbol,
        "timeframe": bt.timeframe,
        "status": bt.status,
        "initial_capital": float(bt.initial_capital),
        "final_capital": float(bt.final_capital) if bt.final_capital else None,
        "total_return_pct": float(bt.total_return_pct) if bt.total_return_pct is not None else None,
        "win_rate": float(bt.win_rate) if bt.win_rate is not None else None,
        "profit_factor": float(bt.profit_factor) if bt.profit_factor is not None else None,
        "max_drawdown_pct": float(bt.max_drawdown_pct) if bt.max_drawdown_pct is not None else None,
        "sharpe_ratio": float(bt.sharpe_ratio) if bt.sharpe_ratio is not None else None,
        "total_trades": bt.total_trades,
        "created_at": bt.created_at.isoformat(),
        "completed_at": bt.completed_at.isoformat() if bt.completed_at else None,
    }

    if bt.result_json:
        full = json.loads(bt.result_json)
        summary["trades"] = full.get("trades", [])
        summary["equity_curve"] = full.get("equity_curve", [])
    else:
        summary["trades"] = []
        summary["equity_curve"] = []

    return summary
