"""
Milestone 3 — Strategy module tests.
All tests run without a live API — candle data is generated synthetically.
"""
import pytest
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from app.strategies.base import Signal, InsufficientDataError
from app.strategies.indicators import candles_to_df
from app.strategies.day_trading import DayTradingStrategy, DayTradingParameters
from app.strategies.swing_trading import SwingTradingStrategy, SwingTradingParameters
from app.strategies.long_term import LongTermStrategy, LongTermParameters, FundamentalsScore, set_fundamentals
from app.strategies.engine import list_strategies, enable_strategy, disable_strategy


# ---------------------------------------------------------------------------
# Candle factories
# ---------------------------------------------------------------------------

def _trending_up_candles(n: int, start_price: float = 1000.0, interval_minutes: int = 1440) -> list[dict]:
    """
    Produce candles in an uptrend with alternating days to keep RSI < 75.
    Every 3rd candle is a small pullback to keep indicators realistic.
    """
    candles = []
    price = start_price
    start = datetime(2023, 1, 2, 0, 0, 0, tzinfo=UTC)
    for i in range(n):
        ts = start + timedelta(minutes=i * interval_minutes)
        # Alternate: 2 up days, 1 small down day — prevents RSI from reaching 100
        if i % 3 == 2:
            change = 0.998  # small pullback
        else:
            change = 1.004  # moderate gain
        price *= change
        candles.append({
            "timestamp": ts,
            "open": price / change,
            "high": price * 1.005,
            "low": price * 0.994,
            "close": price,
            "volume": 2_000_000 + i * 10_000,
        })
    return candles


def _trending_down_candles(n: int, start_price: float = 2000.0, interval_minutes: int = 1440) -> list[dict]:
    """Produce candles in a consistent downtrend."""
    candles = []
    price = start_price
    start = datetime(2023, 1, 2, 0, 0, 0, tzinfo=UTC)
    for i in range(n):
        ts = start + timedelta(minutes=i * interval_minutes)
        price *= 0.997
        candles.append({
            "timestamp": ts,
            "open": price * 1.002,
            "high": price * 1.003,
            "low": price * 0.995,
            "close": price,
            "volume": 1_500_000,
        })
    return candles


def _flat_low_volume_candles(n: int, price: float = 1000.0) -> list[dict]:
    """Flat price, low volume."""
    start = datetime(2023, 1, 2, 0, 0, 0, tzinfo=UTC)
    return [
        {
            "timestamp": start + timedelta(days=i),
            "open": price,
            "high": price * 1.001,
            "low": price * 0.999,
            "close": price,
            "volume": 50_000,
        }
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# Parameter validation
# ---------------------------------------------------------------------------

def test_day_trading_parameters_valid():
    s = DayTradingStrategy()
    assert s.validate_parameters() is True


def test_swing_trading_parameters_valid():
    s = SwingTradingStrategy()
    assert s.validate_parameters() is True


def test_long_term_parameters_valid():
    s = LongTermStrategy()
    assert s.validate_parameters() is True


def test_day_trading_bad_ema_order():
    p = DayTradingParameters(ema_fast=50, ema_slow=9)  # inverted
    s = DayTradingStrategy(p)
    assert s.validate_parameters() is False


def test_swing_trading_bad_ema_order():
    p = SwingTradingParameters(ema_short=200, ema_mid=50, ema_long=20)
    s = SwingTradingStrategy(p)
    assert s.validate_parameters() is False


# ---------------------------------------------------------------------------
# Insufficient data guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_day_trading_insufficient_data():
    s = DayTradingStrategy()
    with pytest.raises(InsufficientDataError):
        await s.analyze("005930", "KR", _trending_up_candles(10, interval_minutes=1))


@pytest.mark.asyncio
async def test_swing_trading_insufficient_data():
    s = SwingTradingStrategy()
    with pytest.raises(InsufficientDataError):
        await s.analyze("005930", "KR", _trending_up_candles(50))


@pytest.mark.asyncio
async def test_long_term_insufficient_data():
    s = LongTermStrategy()
    with pytest.raises(InsufficientDataError):
        await s.analyze("005930", "KR", _trending_up_candles(100))


# ---------------------------------------------------------------------------
# Signal shape validation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_day_trading_returns_signal_object():
    s = DayTradingStrategy()
    candles = _trending_up_candles(100, interval_minutes=1)
    signal = await s.analyze("005930", "KR", candles)
    assert isinstance(signal, Signal)
    assert signal.action in ("buy", "sell", "hold")
    assert signal.symbol == "005930"
    assert signal.market == "KR"
    assert 0.0 <= signal.confidence <= 1.0
    assert signal.strategy_name == s.name


@pytest.mark.asyncio
async def test_swing_trading_returns_signal_object():
    s = SwingTradingStrategy()
    candles = _trending_up_candles(260)
    signal = await s.analyze("AAPL", "US", candles)
    assert isinstance(signal, Signal)
    assert signal.action in ("buy", "sell", "hold")


@pytest.mark.asyncio
async def test_long_term_returns_signal_object():
    s = LongTermStrategy()
    candles = _trending_up_candles(300)
    signal = await s.analyze("005930", "KR", candles)
    assert isinstance(signal, Signal)
    assert signal.action in ("buy", "sell", "hold")


# ---------------------------------------------------------------------------
# Downtrend should produce HOLD or SELL, not BUY
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_day_trading_downtrend_no_buy():
    s = DayTradingStrategy()
    candles = _trending_down_candles(100, interval_minutes=1)
    signal = await s.analyze("005930", "KR", candles)
    assert signal.action != "buy", f"Should not buy in downtrend, got: {signal.reason}"


@pytest.mark.asyncio
async def test_swing_trading_downtrend_no_buy():
    s = SwingTradingStrategy()
    candles = _trending_down_candles(260)
    signal = await s.analyze("005930", "KR", candles)
    assert signal.action != "buy", f"Should not buy in downtrend"


@pytest.mark.asyncio
async def test_long_term_downtrend_no_buy():
    s = LongTermStrategy()
    candles = _trending_down_candles(300)
    signal = await s.analyze("005930", "KR", candles)
    assert signal.action != "buy", f"Long-term should not buy in downtrend"


# ---------------------------------------------------------------------------
# Stop loss is set on buy signals
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_day_trading_buy_has_stop_loss():
    s = DayTradingStrategy()
    candles = _trending_up_candles(100, interval_minutes=1)
    signal = await s.analyze("005930", "KR", candles)
    if signal.action == "buy":
        assert signal.stop_loss is not None
        assert signal.stop_loss < Decimal(str(candles[-1]["close"]))


@pytest.mark.asyncio
async def test_swing_trading_buy_has_stop_loss():
    s = SwingTradingStrategy()
    candles = _trending_up_candles(260)
    signal = await s.analyze("005930", "KR", candles)
    if signal.action == "buy":
        assert signal.stop_loss is not None
        assert signal.stop_loss < Decimal(str(candles[-1]["close"]))


# ---------------------------------------------------------------------------
# Fundamentals scoring (long-term strategy)
# ---------------------------------------------------------------------------

def test_fundamentals_score_composite():
    score = FundamentalsScore(
        symbol="AAPL",
        revenue_growth_score=80.0,
        earnings_score=85.0,
        valuation_score=60.0,
        cash_flow_score=90.0,
        debt_score=95.0,
        moat_score=90.0,
    )
    assert 70 < score.composite < 100


def test_fundamentals_composite_weighted_correctly():
    # Valuation has 25% weight — make it very low
    score = FundamentalsScore(
        symbol="TEST",
        valuation_score=0.0,  # very bad
        revenue_growth_score=100.0,
        earnings_score=100.0,
        cash_flow_score=100.0,
        debt_score=100.0,
        moat_score=100.0,
    )
    # composite < 100 because valuation is 0 with 25% weight
    assert score.composite < 100
    assert score.composite > 50  # other scores are perfect


@pytest.mark.asyncio
async def test_long_term_fundamentals_required_blocks_entry():
    # Use rsi_max_entry=90 so the RSI overbought exit doesn't interfere
    p = LongTermParameters(require_fundamentals=True, min_fundamentals_score=70.0, rsi_max_entry=90.0, rsi_overbought_exit=90.0)
    s = LongTermStrategy(p)
    # No fundamentals loaded for this symbol
    candles = _trending_up_candles(300)
    signal = await s.analyze("NOFUND_TEST", "KR", candles)
    assert signal.action == "hold"
    assert "fundamentals" in signal.reason.lower()


@pytest.mark.asyncio
async def test_long_term_fundamentals_pass_allows_entry():
    set_fundamentals(FundamentalsScore(
        symbol="GOODCO_TEST",
        revenue_growth_score=90.0,
        earnings_score=85.0,
        valuation_score=75.0,
        cash_flow_score=88.0,
        debt_score=92.0,
        moat_score=80.0,
    ))
    # rsi_max_entry=90 avoids triggering RSI overbought exit on synthetic uptrend data
    p = LongTermParameters(require_fundamentals=True, min_fundamentals_score=70.0, rsi_max_entry=90.0, rsi_overbought_exit=90.0)
    s = LongTermStrategy(p)
    candles = _trending_up_candles(300)
    signal = await s.analyze("GOODCO_TEST", "KR", candles)
    # With strong uptrend + good fundamentals, should get buy or at least not be blocked by fundamentals
    assert signal.action in ("buy", "hold")
    if signal.action == "hold":
        assert "fundamentals" not in signal.reason.lower()


# ---------------------------------------------------------------------------
# Strategy engine
# ---------------------------------------------------------------------------

def test_list_strategies_returns_all_three():
    strategies = list_strategies()
    types = {s["type"] for s in strategies}
    assert types == {"day", "swing", "longterm"}


def test_enable_disable_strategy():
    enable_strategy("day")
    strategies = list_strategies()
    day = next(s for s in strategies if s["type"] == "day")
    assert day["is_enabled"] is True

    disable_strategy("day")
    strategies = list_strategies()
    day = next(s for s in strategies if s["type"] == "day")
    assert day["is_enabled"] is False


def test_enable_unknown_strategy_returns_false():
    assert enable_strategy("unknown_strategy") is False


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_strategies_list_endpoint(client):
    response = await client.get("/strategies")
    assert response.status_code == 200
    data = response.json()
    assert "strategies" in data
    assert len(data["strategies"]) == 3


@pytest.mark.asyncio
async def test_enable_strategy_endpoint(client):
    response = await client.post("/strategies/swing/enable")
    assert response.status_code == 200
    data = response.json()
    assert "enabled" in data["message"].lower()


@pytest.mark.asyncio
async def test_enable_unknown_strategy_404(client):
    response = await client.post("/strategies/alien/enable")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_fundamentals_endpoint_set_and_get(client):
    response = await client.post(
        "/strategies/fundamentals/TESTCO",
        json={
            "revenue_growth_score": 80.0,
            "earnings_score": 75.0,
            "valuation_score": 65.0,
            "cash_flow_score": 85.0,
            "debt_score": 70.0,
            "moat_score": 60.0,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "TESTCO"
    assert "composite_score" in data

    get_resp = await client.get("/strategies/fundamentals/TESTCO")
    assert get_resp.status_code == 200
    assert get_resp.json()["symbol"] == "TESTCO"
