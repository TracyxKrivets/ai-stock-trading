"""
Strategy Engine — runs enabled strategies against a watchlist.
Fetches candle data, calls each strategy, returns signals.
Strategies run independently; none can override the risk manager.
"""
from __future__ import annotations
import asyncio
import structlog
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.strategies.base import Signal, InsufficientDataError
from app.strategies.day_trading import DayTradingStrategy, DayTradingParameters
from app.strategies.swing_trading import SwingTradingStrategy, SwingTradingParameters
from app.strategies.long_term import LongTermStrategy, LongTermParameters
from app.services.market_data import get_candles

log = structlog.get_logger()

# Default strategy instances (parameters can be overridden via API)
_strategies = {
    "day": DayTradingStrategy(),
    "swing": SwingTradingStrategy(),
    "longterm": LongTermStrategy(),
}

# Candle requirements per strategy type
_CANDLE_CONFIG = {
    "day":      {"interval": "1m",  "count": 100},
    "swing":    {"interval": "1d",  "count": 250},
    "longterm": {"interval": "1d",  "count": 300},
}


def get_strategy(strategy_type: str):
    return _strategies.get(strategy_type)


def list_strategies() -> list[dict]:
    return [
        {
            "type": k,
            "name": s.name,
            "is_enabled": s.is_enabled,
            "parameters_valid": s.validate_parameters(),
        }
        for k, s in _strategies.items()
    ]


def enable_strategy(strategy_type: str) -> bool:
    s = _strategies.get(strategy_type)
    if s:
        s.is_enabled = True
        return True
    return False


def disable_strategy(strategy_type: str) -> bool:
    s = _strategies.get(strategy_type)
    if s:
        s.is_enabled = False
        return True
    return False


async def analyze_symbol(
    symbol: str,
    market: str,
    strategy_type: str,
    db: Optional[AsyncSession] = None,
) -> Signal:
    """
    Run a single strategy against one symbol and return its signal.
    Fetches candle data automatically.
    """
    strategy = _strategies.get(strategy_type)
    if strategy is None:
        raise ValueError(f"Unknown strategy type: {strategy_type}. Available: {list(_strategies)}")

    cfg = _CANDLE_CONFIG[strategy_type]
    candles = await get_candles(symbol, cfg["interval"], cfg["count"], db=db)

    if not candles:
        return strategy.hold(symbol, market, "No candle data available — Toss API may not be configured")

    try:
        return await strategy.analyze(symbol, market, candles)
    except InsufficientDataError as e:
        return strategy.hold(symbol, market, str(e))
    except Exception as e:
        log.error("Strategy analysis error", strategy=strategy_type, symbol=symbol, error=str(e))
        return strategy.hold(symbol, market, f"Analysis error: {e}")


async def run_all_strategies(
    watchlist: list[tuple[str, str]],  # [(symbol, market), ...]
    db: Optional[AsyncSession] = None,
) -> list[Signal]:
    """
    Run all enabled strategies against the watchlist concurrently.
    Returns all actionable signals (buy/sell only, excluding holds).
    """
    enabled = [k for k, s in _strategies.items() if s.is_enabled]
    if not enabled:
        log.info("No strategies enabled — no signals generated")
        return []

    tasks = [
        analyze_symbol(symbol, market, strategy_type, db)
        for symbol, market in watchlist
        for strategy_type in enabled
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    signals: list[Signal] = []
    for r in results:
        if isinstance(r, Exception):
            log.error("Strategy task error", error=str(r))
        elif isinstance(r, Signal) and r.is_actionable():
            signals.append(r)

    return signals
