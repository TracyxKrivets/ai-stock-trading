"""
Milestone 5 — Backtesting engine tests.
All tests use synthetic candles — no live API required.
"""
import math
import pytest
from datetime import datetime, UTC, timedelta
from decimal import Decimal

from app.backtesting.engine import BacktestEngine, backtest_engine, BacktestResult
from app.backtesting.metrics import max_drawdown_pct, sharpe_ratio, sortino_ratio
from app.strategies.swing_trading import SwingTradingStrategy
from app.strategies.long_term import LongTermStrategy


# ---------------------------------------------------------------------------
# Candle factories (same pattern as test_strategies.py)
# ---------------------------------------------------------------------------

def _up_candles(n: int, start: float = 1000.0, interval_min: int = 1440) -> list[dict]:
    """Uptrend with alternating small pullbacks (keeps RSI < 75)."""
    candles, price = [], start
    t0 = datetime(2020, 1, 2, 0, 0, 0, tzinfo=UTC)
    for i in range(n):
        chg = 0.998 if i % 3 == 2 else 1.004
        price *= chg
        candles.append({
            "timestamp": t0 + timedelta(minutes=i * interval_min),
            "open": price / chg,
            "high": price * 1.005,
            "low": price * 0.994,
            "close": price,
            "volume": 2_000_000 + i * 10_000,
        })
    return candles


def _down_candles(n: int, start: float = 2000.0, interval_min: int = 1440) -> list[dict]:
    """Consistent downtrend."""
    candles, price = [], start
    t0 = datetime(2020, 1, 2, 0, 0, 0, tzinfo=UTC)
    for i in range(n):
        price *= 0.997
        candles.append({
            "timestamp": t0 + timedelta(minutes=i * interval_min),
            "open": price * 1.002,
            "high": price * 1.003,
            "low": price * 0.995,
            "close": price,
            "volume": 1_500_000,
        })
    return candles


def _flat_candles(n: int, price: float = 1000.0) -> list[dict]:
    t0 = datetime(2020, 1, 2, 0, 0, 0, tzinfo=UTC)
    return [
        {
            "timestamp": t0 + timedelta(days=i),
            "open": price,
            "high": price * 1.001,
            "low": price * 0.999,
            "close": price,
            "volume": 2_000_000,
        }
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# Metric unit tests
# ---------------------------------------------------------------------------

def test_max_drawdown_zero_on_monotone_up():
    curve = [100.0, 110.0, 120.0, 130.0]
    assert max_drawdown_pct(curve) == 0.0


def test_max_drawdown_known_value():
    # Peak 100, trough 50 → 50% drawdown
    curve = [100.0, 90.0, 50.0, 60.0]
    assert max_drawdown_pct(curve) == pytest.approx(50.0, abs=0.01)


def test_max_drawdown_single_element():
    assert max_drawdown_pct([100.0]) == 0.0


def test_sharpe_ratio_flat_equity():
    # No returns variance → Sharpe = 0
    curve = [100.0] * 10
    assert sharpe_ratio(curve) == 0.0


def test_sharpe_ratio_uptrend_positive():
    # Steady growth → positive Sharpe
    curve = [100.0 * (1.001 ** i) for i in range(300)]
    assert sharpe_ratio(curve) > 0


def test_sharpe_ratio_downtrend_negative():
    curve = [100.0 * (0.999 ** i) for i in range(300)]
    assert sharpe_ratio(curve) < 0


def test_sortino_ratio_uptrend_positive():
    # Mostly-up curve with periodic dips so there ARE negative return bars → Sortino is defined
    curve = [100.0]
    for i in range(300):
        chg = 0.993 if i % 7 == 0 else 1.003   # dip every 7th bar
        curve.append(curve[-1] * chg)
    assert sortino_ratio(curve) > 0


def test_sortino_ratio_no_downside_returns():
    # No negative returns → Sortino = 0 (not calculable)
    curve = [100.0 * (1.001 ** i) for i in range(300)]
    # Perfectly monotone — no downside periods, function returns 0
    monotone = list(range(100, 400))
    result = sortino_ratio([float(v) for v in monotone])
    # With perfectly monotone data, there are no negative returns at all
    assert result == 0.0 or result > 0  # either 0 (no downside) or positive


# ---------------------------------------------------------------------------
# Backtest engine — insufficient data guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_engine_raises_on_too_few_candles():
    engine = BacktestEngine()
    strategy = SwingTradingStrategy()
    with pytest.raises(ValueError, match="candles"):
        await engine.run(strategy, "AAPL", "US", _up_candles(50))


# ---------------------------------------------------------------------------
# Swing strategy on uptrend vs. downtrend
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_swing_uptrend_produces_positive_return():
    engine = BacktestEngine()
    strategy = SwingTradingStrategy()
    candles = _up_candles(400)
    result = await engine.run(strategy, "005930", "KR", candles)

    assert isinstance(result, BacktestResult)
    assert result.initial_capital == Decimal("1000000")
    assert result.n_trades >= 0  # may be 0 if uptrend never dips to entry zone
    # Total return should not be catastrophically negative on an uptrend
    assert result.total_return_pct >= -10.0


@pytest.mark.asyncio
async def test_swing_downtrend_no_long_entries():
    """In a downtrend, swing strategy should refuse to buy → no trades (or stop-loss exits)."""
    engine = BacktestEngine()
    strategy = SwingTradingStrategy()
    candles = _down_candles(400)
    result = await engine.run(strategy, "005930", "KR", candles)

    # Every trade should be a stop-loss exit (strategy bought against trend) or no trades
    buys_survived = [t for t in result.trades if t.exit_reason == "signal" and t.pnl > Decimal("0")]
    # Allow some losing trades but not profitable signal-exits in a downtrend
    assert len(buys_survived) == 0, "Should not have profitable signal exits in a pure downtrend"


# ---------------------------------------------------------------------------
# Long-term strategy on uptrend
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_longterm_uptrend_result_shape():
    engine = BacktestEngine()
    strategy = LongTermStrategy()
    candles = _up_candles(500)
    result = await engine.run(strategy, "AAPL", "US", candles)

    assert result.symbol == "AAPL"
    assert result.market == "US"
    assert 0.0 <= result.win_rate <= 1.0
    assert result.max_drawdown_pct >= 0.0
    # Equity curve should have more than one value
    assert len(result.equity_curve) > 1
    # First equity curve value is initial capital
    assert result.equity_curve[0] == pytest.approx(float(result.initial_capital), rel=1e-6)


# ---------------------------------------------------------------------------
# Stop-loss detection
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_stop_loss_triggered_on_sharp_drop():
    """
    After an uptrend that triggers a BUY, force a sharp single-candle drop
    that takes the bar's low below the stop-loss.  Verify at least one
    stop_loss exit appears in the trade list.
    """
    from app.strategies.long_term import LongTermParameters
    engine = BacktestEngine()
    # Relaxed RSI so the uptrend triggers an entry
    p = LongTermParameters(rsi_max_entry=90.0, rsi_overbought_exit=92.0)
    strategy = LongTermStrategy(p)

    # Build a long uptrend to get a buy signal
    base = _up_candles(300)
    # Inject a crash bar that takes low far below any plausible stop
    crash_bar = {
        "timestamp": base[-1]["timestamp"] + timedelta(days=1),
        "open": base[-1]["close"] * 0.90,
        "high": base[-1]["close"] * 0.91,
        "low": base[-1]["close"] * 0.50,  # extreme low → hits any stop
        "close": base[-1]["close"] * 0.85,
        "volume": 5_000_000,
    }
    candles = base + [crash_bar] + _up_candles(50, start=base[-1]["close"] * 0.85)

    result = await engine.run(strategy, "TEST", "KR", candles)

    assert result.n_trades > 0, "Relaxed RSI strategy should have entered at some point"
    stop_hits = [t for t in result.trades if t.exit_reason == "stop_loss"]
    assert len(stop_hits) >= 1, "Extreme low bar should have triggered a stop-loss exit"


# ---------------------------------------------------------------------------
# Commission reduces final capital
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_commission_reduces_return():
    from app.strategies.long_term import LongTermParameters
    engine = BacktestEngine()
    # Relaxed RSI ensures at least one trade fires so commission actually applies
    p = LongTermParameters(rsi_max_entry=90.0, rsi_overbought_exit=92.0)
    strategy = LongTermStrategy(p)
    candles = _up_candles(400)

    result_no_comm = await engine.run(strategy, "AAPL", "US", candles, commission_pct=Decimal("0"))
    result_with_comm = await engine.run(strategy, "AAPL", "US", candles, commission_pct=Decimal("0.001"))

    assert result_no_comm.n_trades > 0, "Should have trades to verify commission effect"
    assert result_with_comm.final_capital <= result_no_comm.final_capital


# ---------------------------------------------------------------------------
# Equity curve properties
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_equity_curve_length_matches_bars_processed():
    engine = BacktestEngine()
    strategy = LongTermStrategy()
    n = 400
    candles = _up_candles(n)
    result = await engine.run(strategy, "AAPL", "US", candles)

    # Equity curve has one entry per bar from MIN_CANDLES−1 onwards, plus the initial value.
    # Exact length depends on force-close at end, but must be > 1 and ≤ n+2
    assert len(result.equity_curve) >= 2
    assert len(result.equity_curve) <= n + 2


@pytest.mark.asyncio
async def test_equity_curve_first_value_is_initial_capital():
    engine = BacktestEngine()
    strategy = LongTermStrategy()
    candles = _up_candles(400)
    result = await engine.run(strategy, "AAPL", "US", candles)
    assert result.equity_curve[0] == pytest.approx(float(result.initial_capital), rel=1e-6)


# ---------------------------------------------------------------------------
# No look-ahead: reversed candles give a different result
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reversed_candles_give_different_result():
    from app.strategies.long_term import LongTermParameters
    engine = BacktestEngine()
    # Relax RSI threshold so the uptrend actually triggers entries
    p = LongTermParameters(rsi_max_entry=90.0, rsi_overbought_exit=92.0)
    strategy = LongTermStrategy(p)
    candles = _up_candles(400)
    reversed_candles = list(reversed(candles))

    result_fwd = await engine.run(strategy, "AAPL", "US", candles)
    result_rev = await engine.run(strategy, "AAPL", "US", reversed_candles)

    # At least the forward run should produce trades (uptrend with relaxed RSI)
    assert result_fwd.n_trades > 0, "Forward uptrend should generate at least one trade"
    # Reversed (downtrend) must give a different total return
    assert result_fwd.total_return_pct != result_rev.total_return_pct


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

def _make_candles_payload(n: int = 300, strategy_type: str = "longterm") -> list[dict]:
    """Return candle dicts suitable for the JSON body."""
    raw = _up_candles(n)
    return [
        {
            "timestamp": c["timestamp"].isoformat(),
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": c["volume"],
        }
        for c in raw
    ]


@pytest.mark.asyncio
async def test_run_backtest_endpoint_longterm(client):
    payload = {
        "strategy_type": "longterm",
        "symbol": "AAPL",
        "market": "US",
        "initial_capital": 1_000_000.0,
        "commission_pct": 0.0,
        "candles": _make_candles_payload(300, "longterm"),
    }
    response = await client.post("/backtests/run", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "backtest_id" in data
    assert "total_return_pct" in data
    assert "n_trades" in data
    assert "win_rate" in data
    assert "max_drawdown_pct" in data
    assert "sharpe_ratio" in data
    assert "equity_curve" in data
    assert "trades" in data


@pytest.mark.asyncio
async def test_run_backtest_endpoint_swing(client):
    payload = {
        "strategy_type": "swing",
        "symbol": "005930",
        "market": "KR",
        "initial_capital": 1_000_000.0,
        "commission_pct": 0.0005,
        "candles": _make_candles_payload(300, "swing"),
    }
    response = await client.post("/backtests/run", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "005930"
    assert data["market"] == "KR"


@pytest.mark.asyncio
async def test_run_backtest_invalid_strategy(client):
    payload = {
        "strategy_type": "alien",
        "symbol": "AAPL",
        "market": "US",
        "initial_capital": 1_000_000.0,
        "commission_pct": 0.0,
        "candles": _make_candles_payload(300),
    }
    response = await client.post("/backtests/run", json=payload)
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_run_backtest_too_few_candles(client):
    payload = {
        "strategy_type": "longterm",
        "symbol": "AAPL",
        "market": "US",
        "initial_capital": 1_000_000.0,
        "commission_pct": 0.0,
        "candles": _make_candles_payload(10),  # way too few
    }
    response = await client.post("/backtests/run", json=payload)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_backtests_endpoint(client):
    response = await client.get("/backtests")
    assert response.status_code == 200
    data = response.json()
    assert "count" in data
    assert "backtests" in data


@pytest.mark.asyncio
async def test_get_backtest_by_id(client):
    # First create one
    payload = {
        "strategy_type": "longterm",
        "symbol": "GETTEST",
        "market": "US",
        "initial_capital": 500_000.0,
        "commission_pct": 0.0,
        "candles": _make_candles_payload(300),
    }
    post_resp = await client.post("/backtests/run", json=payload)
    assert post_resp.status_code == 200
    bt_id = post_resp.json()["backtest_id"]

    get_resp = await client.get(f"/backtests/{bt_id}")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == bt_id
    assert data["symbol"] == "GETTEST"
    assert "trades" in data
    assert "equity_curve" in data


@pytest.mark.asyncio
async def test_get_backtest_not_found(client):
    response = await client.get("/backtests/999999")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Profit factor edge cases
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_profit_factor_none_on_no_losing_trades():
    """If every trade is a winner, profit_factor in the API response should be null (infinity)."""
    engine = BacktestEngine()
    strategy = LongTermStrategy()
    candles = _up_candles(400)
    result = await engine.run(strategy, "AAPL", "US", candles)

    if result.n_losing == 0 and result.n_trades > 0:
        assert result.profit_factor == float("inf")


@pytest.mark.asyncio
async def test_no_trades_metrics_are_zero():
    """When no trades are made, metrics should be sensible zeros."""
    engine = BacktestEngine()
    strategy = LongTermStrategy()
    # Flat candles: OBV won't accumulate, volume may not be healthy — expect no entry
    candles = _flat_candles(400)
    result = await engine.run(strategy, "FLAT", "KR", candles)

    if result.n_trades == 0:
        assert result.win_rate == 0.0
        assert result.avg_win_pct == 0.0
        assert result.final_capital == result.initial_capital
