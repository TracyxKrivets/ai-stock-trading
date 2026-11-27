"""
Milestone 4 — Risk Management tests.
All tests run without a live API or real market hours.
"""
import pytest
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from unittest.mock import patch

from app.risk.state import RiskState, RecentOrder, risk_state
from app.risk.manager import (
    RiskManager,
    RiskViolation,
    check_emergency_stop,
    check_paper_mode,
    check_leverage_margin,
    check_market_hours,
    check_cash_balance,
    check_duplicate_order,
    check_daily_loss,
    check_weekly_loss,
    check_data_freshness,
    calculate_position_size,
    DUPLICATE_ORDER_WINDOW_SECONDS,
    DATA_FRESHNESS_SECONDS,
)
from app.strategies.base import Signal


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fresh_state() -> RiskState:
    return RiskState()


def _buy_signal(symbol: str = "AAPL", market: str = "US") -> Signal:
    return Signal(
        action="buy",
        symbol=symbol,
        market=market,
        quantity=Decimal("1"),
        price=Decimal("150.00"),
        reason="test",
        confidence=0.8,
        stop_loss=Decimal("145.00"),
        strategy_name="test_strategy",
    )


# ---------------------------------------------------------------------------
# RiskState unit tests
# ---------------------------------------------------------------------------

def test_risk_state_initial_values():
    state = _fresh_state()
    assert state.emergency_stop is False
    assert state.daily_pnl == Decimal("0")
    assert state.weekly_pnl == Decimal("0")
    assert state.recent_orders == []


def test_risk_state_add_pnl():
    state = _fresh_state()
    state.add_pnl(Decimal("500"))
    assert state.get_daily_pnl() == Decimal("500")
    assert state.get_weekly_pnl() == Decimal("500")


def test_risk_state_add_negative_pnl():
    state = _fresh_state()
    state.add_pnl(Decimal("-200"))
    assert state.get_daily_pnl() == Decimal("-200")


def test_risk_state_record_order():
    state = _fresh_state()
    order = RecentOrder(
        symbol="AAPL",
        side="buy",
        strategy_type="day",
        placed_at=datetime.now(UTC),
    )
    state.record_order(order)
    assert len(state.recent_orders) == 1


def test_risk_state_caps_recent_orders_at_500():
    state = _fresh_state()
    for i in range(510):
        state.record_order(RecentOrder(
            symbol=f"SYM{i}",
            side="buy",
            strategy_type="day",
            placed_at=datetime.now(UTC),
        ))
    assert len(state.recent_orders) == 500


# ---------------------------------------------------------------------------
# Individual check functions
# ---------------------------------------------------------------------------

def test_check_emergency_stop_raises_when_active():
    state = _fresh_state()
    state.emergency_stop = True
    state.emergency_stop_reason = "test halt"
    with pytest.raises(RiskViolation, match="Emergency stop active"):
        check_emergency_stop(state)


def test_check_emergency_stop_passes_when_inactive():
    state = _fresh_state()
    check_emergency_stop(state)  # should not raise


def test_check_paper_mode_passes_by_default():
    check_paper_mode()  # default settings have paper_trading_enabled=True


def test_check_paper_mode_blocks_real_money():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.paper_trading_enabled = True
        mock_settings.toss_real_money_enabled = True
        with pytest.raises(RiskViolation, match="Real-money"):
            check_paper_mode()


def test_check_paper_mode_blocks_when_disabled():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.paper_trading_enabled = False
        mock_settings.toss_real_money_enabled = False
        with pytest.raises(RiskViolation, match="Paper trading is disabled"):
            check_paper_mode()


def test_check_leverage_margin_passes_by_default():
    check_leverage_margin()  # leverage_enabled=False, margin_enabled=False


def test_check_leverage_raises_when_enabled():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.leverage_enabled = True
        mock_settings.margin_enabled = False
        with pytest.raises(RiskViolation, match="Leverage is disabled"):
            check_leverage_margin()


def test_check_margin_raises_when_enabled():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.leverage_enabled = False
        mock_settings.margin_enabled = True
        with pytest.raises(RiskViolation, match="Margin trading is disabled"):
            check_leverage_margin()


def test_check_cash_balance_passes_when_sufficient():
    check_cash_balance(Decimal("10000"), Decimal("5000"))


def test_check_cash_balance_raises_when_insufficient():
    with pytest.raises(RiskViolation, match="Insufficient cash"):
        check_cash_balance(Decimal("1000"), Decimal("5000"))


def test_check_duplicate_order_passes_for_new_order():
    state = _fresh_state()
    check_duplicate_order(state, "AAPL", "buy", "day")


def test_check_duplicate_order_raises_within_window():
    state = _fresh_state()
    state.record_order(RecentOrder(
        symbol="AAPL",
        side="buy",
        strategy_type="day",
        placed_at=datetime.now(UTC),
    ))
    with pytest.raises(RiskViolation, match="Duplicate order"):
        check_duplicate_order(state, "AAPL", "buy", "day")


def test_check_duplicate_order_passes_after_window():
    state = _fresh_state()
    old_time = datetime.now(UTC) - timedelta(seconds=DUPLICATE_ORDER_WINDOW_SECONDS + 10)
    state.record_order(RecentOrder(
        symbol="AAPL",
        side="buy",
        strategy_type="day",
        placed_at=old_time,
    ))
    check_duplicate_order(state, "AAPL", "buy", "day")  # should not raise


def test_check_duplicate_order_different_side_allowed():
    state = _fresh_state()
    state.record_order(RecentOrder(
        symbol="AAPL",
        side="buy",
        strategy_type="day",
        placed_at=datetime.now(UTC),
    ))
    check_duplicate_order(state, "AAPL", "sell", "day")  # sell is a different side → OK


def test_check_duplicate_order_different_symbol_allowed():
    state = _fresh_state()
    state.record_order(RecentOrder(
        symbol="AAPL",
        side="buy",
        strategy_type="day",
        placed_at=datetime.now(UTC),
    ))
    check_duplicate_order(state, "MSFT", "buy", "day")  # different symbol → OK


def test_check_daily_loss_passes_below_limit():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.max_daily_loss_pct = Decimal("0.015")
        check_daily_loss(Decimal("1000000"), Decimal("-5000"))  # 0.5% loss < 1.5%


def test_check_daily_loss_raises_at_limit():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.max_daily_loss_pct = Decimal("0.015")
        with pytest.raises(RiskViolation, match="Daily loss limit"):
            check_daily_loss(Decimal("1000000"), Decimal("-15000"))  # exactly 1.5%


def test_check_daily_loss_passes_on_profit():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.max_daily_loss_pct = Decimal("0.015")
        check_daily_loss(Decimal("1000000"), Decimal("5000"))  # profit → pass


def test_check_weekly_loss_passes_below_limit():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.max_weekly_loss_pct = Decimal("0.04")
        check_weekly_loss(Decimal("1000000"), Decimal("-10000"))  # 1% < 4%


def test_check_weekly_loss_raises_at_limit():
    with patch("app.risk.manager.settings") as mock_settings:
        mock_settings.max_weekly_loss_pct = Decimal("0.04")
        with pytest.raises(RiskViolation, match="Weekly loss limit"):
            check_weekly_loss(Decimal("1000000"), Decimal("-40000"))  # exactly 4%


def test_check_data_freshness_passes_for_recent_price():
    fresh_ts = datetime.now(UTC) - timedelta(seconds=30)
    check_data_freshness(fresh_ts)  # should not raise


def test_check_data_freshness_raises_for_stale_price():
    stale_ts = datetime.now(UTC) - timedelta(seconds=DATA_FRESHNESS_SECONDS + 60)
    with pytest.raises(RiskViolation, match="stale"):
        check_data_freshness(stale_ts)


def test_check_data_freshness_raises_for_none():
    with pytest.raises(RiskViolation, match="No price data"):
        check_data_freshness(None)


# ---------------------------------------------------------------------------
# Position sizing
# ---------------------------------------------------------------------------

def test_calculate_position_size_basic():
    # capital=1_000_000, risk_pct=0.5% → risk_amount=5_000
    # entry=1000, stop=950 → risk_per_share=50
    # qty = 5000 / 50 = 100
    qty = calculate_position_size(
        capital=Decimal("1000000"),
        entry_price=Decimal("1000"),
        stop_loss=Decimal("950"),
        risk_pct=Decimal("0.005"),
    )
    assert qty == Decimal("100.0000")


def test_calculate_position_size_zero_entry_raises():
    with pytest.raises(RiskViolation):
        calculate_position_size(
            capital=Decimal("1000000"),
            entry_price=Decimal("0"),
            stop_loss=Decimal("950"),
        )


def test_calculate_position_size_stop_above_entry_raises():
    with pytest.raises(RiskViolation, match="Stop loss must be below"):
        calculate_position_size(
            capital=Decimal("1000000"),
            entry_price=Decimal("900"),
            stop_loss=Decimal("950"),
        )


# ---------------------------------------------------------------------------
# Market hours check
# ---------------------------------------------------------------------------

def test_check_market_hours_kr_open():
    with patch("app.services.market_data.is_kr_market_open", return_value=True):
        check_market_hours("KR")  # should not raise


def test_check_market_hours_kr_closed():
    with patch("app.services.market_data.is_kr_market_open", return_value=False):
        with pytest.raises(RiskViolation, match="Korean market is closed"):
            check_market_hours("KR")


def test_check_market_hours_us_open():
    with patch("app.services.market_data.is_us_market_open", return_value=True):
        check_market_hours("US")  # should not raise


def test_check_market_hours_us_closed():
    with patch("app.services.market_data.is_us_market_open", return_value=False):
        with pytest.raises(RiskViolation, match="US market is closed"):
            check_market_hours("US")


# ---------------------------------------------------------------------------
# Full RiskManager.validate_order pipeline
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_validate_order_emergency_stop_blocks():
    """Emergency stop must block before any other check."""
    risk_state.emergency_stop = True
    risk_state.emergency_stop_reason = "test"
    try:
        manager = RiskManager()
        signal = _buy_signal()
        with pytest.raises(RiskViolation, match="Emergency stop"):
            await manager.validate_order(
                signal=signal,
                capital=Decimal("1000000"),
                available_cash=Decimal("1000000"),
                price_timestamp=datetime.now(UTC),
                skip_market_hours=True,
            )
    finally:
        risk_state.emergency_stop = False
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None


@pytest.mark.asyncio
async def test_validate_order_daily_loss_blocks():
    manager = RiskManager()
    signal = _buy_signal()
    # Inject a large daily loss into the global risk_state
    original_daily = risk_state.daily_pnl
    risk_state.daily_pnl = Decimal("-20000")  # > 1.5% of 1_000_000
    try:
        with pytest.raises(RiskViolation, match="Daily loss limit"):
            await manager.validate_order(
                signal=signal,
                capital=Decimal("1000000"),
                available_cash=Decimal("1000000"),
                price_timestamp=datetime.now(UTC),
                skip_market_hours=True,
            )
    finally:
        risk_state.daily_pnl = original_daily


@pytest.mark.asyncio
async def test_validate_order_weekly_loss_blocks():
    manager = RiskManager()
    signal = _buy_signal()
    original_weekly = risk_state.weekly_pnl
    risk_state.weekly_pnl = Decimal("-50000")  # > 4% of 1_000_000
    try:
        with pytest.raises(RiskViolation, match="Weekly loss limit"):
            await manager.validate_order(
                signal=signal,
                capital=Decimal("1000000"),
                available_cash=Decimal("1000000"),
                price_timestamp=datetime.now(UTC),
                skip_market_hours=True,
            )
    finally:
        risk_state.weekly_pnl = original_weekly


@pytest.mark.asyncio
async def test_validate_order_stale_data_blocks():
    manager = RiskManager()
    signal = _buy_signal()
    stale_ts = datetime.now(UTC) - timedelta(seconds=DATA_FRESHNESS_SECONDS + 120)
    with pytest.raises(RiskViolation, match="stale"):
        await manager.validate_order(
            signal=signal,
            capital=Decimal("1000000"),
            available_cash=Decimal("1000000"),
            price_timestamp=stale_ts,
            skip_market_hours=True,
        )


@pytest.mark.asyncio
async def test_validate_order_insufficient_cash_blocks():
    manager = RiskManager()
    # entry=150, stop=145, risk_per_share=5
    # qty = (1_000_000 * 0.005) / 5 = 1000 shares → required = 150_000
    signal = _buy_signal()
    with pytest.raises(RiskViolation, match="Insufficient cash"):
        await manager.validate_order(
            signal=signal,
            capital=Decimal("1000000"),
            available_cash=Decimal("100"),  # way too low
            price_timestamp=datetime.now(UTC),
            skip_market_hours=True,
        )


@pytest.mark.asyncio
async def test_validate_order_passes_valid_buy():
    manager = RiskManager()
    signal = _buy_signal()
    # Ensure no residual state from other tests
    original_daily = risk_state.daily_pnl
    original_weekly = risk_state.weekly_pnl
    original_stop = risk_state.emergency_stop
    # Clear recent orders so duplicate check doesn't fire
    original_orders = risk_state.recent_orders
    risk_state.recent_orders = []
    risk_state.daily_pnl = Decimal("0")
    risk_state.weekly_pnl = Decimal("0")
    risk_state.emergency_stop = False

    try:
        qty = await manager.validate_order(
            signal=signal,
            capital=Decimal("1000000"),
            available_cash=Decimal("1000000"),
            price_timestamp=datetime.now(UTC),
            skip_market_hours=True,
        )
        assert qty > Decimal("0")
    finally:
        risk_state.daily_pnl = original_daily
        risk_state.weekly_pnl = original_weekly
        risk_state.emergency_stop = original_stop
        risk_state.recent_orders = original_orders


@pytest.mark.asyncio
async def test_validate_order_records_order_on_success():
    manager = RiskManager()
    signal = _buy_signal(symbol="RECORD_TEST")
    original_orders = risk_state.recent_orders
    risk_state.recent_orders = []
    risk_state.daily_pnl = Decimal("0")
    risk_state.weekly_pnl = Decimal("0")
    risk_state.emergency_stop = False

    try:
        await manager.validate_order(
            signal=signal,
            capital=Decimal("1000000"),
            available_cash=Decimal("1000000"),
            price_timestamp=datetime.now(UTC),
            skip_market_hours=True,
        )
        assert any(o.symbol == "RECORD_TEST" for o in risk_state.recent_orders)
    finally:
        risk_state.recent_orders = original_orders


# ---------------------------------------------------------------------------
# Emergency stop trigger / reset
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_trigger_emergency_stop():
    manager = RiskManager()
    original_stop = risk_state.emergency_stop

    try:
        await manager.trigger_emergency_stop("unit test halt")
        assert risk_state.emergency_stop is True
        assert risk_state.emergency_stop_reason == "unit test halt"
        assert risk_state.emergency_stop_at is not None
    finally:
        risk_state.emergency_stop = original_stop
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None


@pytest.mark.asyncio
async def test_reset_emergency_stop():
    manager = RiskManager()
    await manager.trigger_emergency_stop("reset test")
    assert risk_state.emergency_stop is True

    await manager.reset_emergency_stop()
    assert risk_state.emergency_stop is False
    assert risk_state.emergency_stop_reason == ""
    assert risk_state.emergency_stop_at is None


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_risk_status_endpoint(client):
    response = await client.get("/risk")
    assert response.status_code == 200
    data = response.json()
    assert "emergency_stop" in data
    assert "daily_pnl" in data
    assert "weekly_pnl" in data
    assert "limits" in data
    assert "recent_events" in data


@pytest.mark.asyncio
async def test_emergency_stop_endpoint(client):
    original_stop = risk_state.emergency_stop
    try:
        response = await client.post(
            "/risk/emergency-stop",
            json={"reason": "API test trigger"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["emergency_stop"] is True
        assert risk_state.emergency_stop is True
    finally:
        risk_state.emergency_stop = original_stop
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None


@pytest.mark.asyncio
async def test_emergency_stop_empty_reason_rejected(client):
    response = await client.post(
        "/risk/emergency-stop",
        json={"reason": "   "},
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_emergency_stop_reset_endpoint(client):
    # Trigger first
    risk_state.emergency_stop = True
    risk_state.emergency_stop_reason = "test"
    risk_state.emergency_stop_at = datetime.now(UTC)

    try:
        response = await client.post("/risk/emergency-stop/reset")
        assert response.status_code == 200
        data = response.json()
        assert data["emergency_stop"] is False
        assert risk_state.emergency_stop is False
    finally:
        risk_state.emergency_stop = False
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None


@pytest.mark.asyncio
async def test_emergency_stop_reset_when_not_active(client):
    risk_state.emergency_stop = False
    response = await client.post("/risk/emergency-stop/reset")
    assert response.status_code == 400
