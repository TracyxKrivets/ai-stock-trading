from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Optional
from app.database import get_db
from app.models.strategy import Strategy
from app.strategies.engine import (
    list_strategies, enable_strategy, disable_strategy, analyze_symbol,
)
from app.strategies.long_term import FundamentalsScore, set_fundamentals, get_fundamentals

router = APIRouter()


# ---------------------------------------------------------------------------
# Strategy listing and control
# ---------------------------------------------------------------------------

@router.get("/strategies", tags=["Strategies"])
async def list_all_strategies(db: AsyncSession = Depends(get_db)):
    """List all three trading strategies and their current status."""
    return {
        "strategies": list_strategies(),
        "note": "Use POST /strategies/{type}/enable to activate a strategy.",
    }


@router.post("/strategies/{strategy_id}/enable", tags=["Strategies"])
async def enable_strategy_endpoint(strategy_id: str, db: AsyncSession = Depends(get_db)):
    """Enable a strategy (day | swing | longterm)."""
    if enable_strategy(strategy_id):
        return {"message": f"Strategy '{strategy_id}' enabled", "id": strategy_id}
    raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found. Valid: day, swing, longterm")


@router.post("/strategies/{strategy_id}/disable", tags=["Strategies"])
async def disable_strategy_endpoint(strategy_id: str, db: AsyncSession = Depends(get_db)):
    """Disable a strategy."""
    if disable_strategy(strategy_id):
        return {"message": f"Strategy '{strategy_id}' disabled", "id": strategy_id}
    raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found. Valid: day, swing, longterm")


# ---------------------------------------------------------------------------
# On-demand analysis
# ---------------------------------------------------------------------------

@router.get("/strategies/{strategy_id}/analyze", tags=["Strategies"])
async def analyze(
    strategy_id: str,
    symbol: str = Query(..., description="Stock symbol, e.g. 005930 or AAPL"),
    market: str = Query("KR", description="KR or US"),
    db: AsyncSession = Depends(get_db),
):
    """
    Run one strategy on a single symbol and return the signal.
    Does not place any orders — analysis only.
    strategy_id: day | swing | longterm
    """
    valid = ["day", "swing", "longterm"]
    if strategy_id not in valid:
        raise HTTPException(status_code=404, detail=f"Strategy '{strategy_id}' not found. Valid: {valid}")

    signal = await analyze_symbol(symbol.upper(), market.upper(), strategy_id, db)
    return {
        "symbol": signal.symbol,
        "market": signal.market,
        "strategy": signal.strategy_name,
        "action": signal.action,
        "confidence": signal.confidence,
        "reason": signal.reason,
        "stop_loss": str(signal.stop_loss) if signal.stop_loss else None,
        "take_profit": str(signal.take_profit) if signal.take_profit else None,
        "metadata": signal.metadata,
    }


# ---------------------------------------------------------------------------
# Fundamentals (long-term strategy only)
# ---------------------------------------------------------------------------

class FundamentalsInput(BaseModel):
    revenue_growth_score: float = Field(50.0, ge=0, le=100)
    earnings_score: float = Field(50.0, ge=0, le=100)
    valuation_score: float = Field(50.0, ge=0, le=100)
    cash_flow_score: float = Field(50.0, ge=0, le=100)
    debt_score: float = Field(50.0, ge=0, le=100)
    moat_score: float = Field(50.0, ge=0, le=100)


@router.post("/strategies/fundamentals/{symbol}", tags=["Strategies"])
async def set_fundamentals_score(symbol: str, data: FundamentalsInput):
    """
    Manually set fundamentals data for a symbol (used by the long-term strategy).
    Each score is 0–100 (higher = better).

    Scoring guidance:
      revenue_growth_score: 90 = >30% YoY growth, 50 = ~10% growth, 20 = declining
      earnings_score:       90 = expanding margins + EPS growth, 50 = stable, 20 = losses
      valuation_score:      90 = P/E well below sector avg, 50 = fair, 20 = very expensive
      cash_flow_score:      90 = FCF yield >5%, 50 = FCF positive, 20 = cash burn
      debt_score:           90 = net cash, 50 = manageable debt, 20 = high leverage
      moat_score:           90 = strong brand/monopoly, 50 = average, 20 = commodity

    Future: automate from DART (KR) or SEC EDGAR (US).
    """
    score = FundamentalsScore(
        symbol=symbol.upper(),
        revenue_growth_score=data.revenue_growth_score,
        earnings_score=data.earnings_score,
        valuation_score=data.valuation_score,
        cash_flow_score=data.cash_flow_score,
        debt_score=data.debt_score,
        moat_score=data.moat_score,
    )
    set_fundamentals(score)
    return {
        "symbol": symbol.upper(),
        "composite_score": round(score.composite, 2),
        "breakdown": {
            "revenue_growth": data.revenue_growth_score,
            "earnings": data.earnings_score,
            "valuation": data.valuation_score,
            "cash_flow": data.cash_flow_score,
            "debt": data.debt_score,
            "moat": data.moat_score,
        },
    }


@router.get("/strategies/fundamentals/{symbol}", tags=["Strategies"])
async def get_fundamentals_score(symbol: str):
    """Get the stored fundamentals score for a symbol."""
    score = get_fundamentals(symbol.upper())
    if not score:
        return {
            "symbol": symbol.upper(),
            "message": "No fundamentals data loaded. Use POST /strategies/fundamentals/{symbol}",
        }
    return {
        "symbol": score.symbol,
        "composite_score": round(score.composite, 2),
        "breakdown": {
            "revenue_growth": score.revenue_growth_score,
            "earnings": score.earnings_score,
            "valuation": score.valuation_score,
            "cash_flow": score.cash_flow_score,
            "debt": score.debt_score,
            "moat": score.moat_score,
        },
    }
