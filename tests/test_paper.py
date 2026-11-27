"""
Milestone 6 — Paper Trading Engine tests.
All tests run with skip_market_hours=True so they pass outside trading hours.
"""
import pytest
from decimal import Decimal
from datetime import datetime, UTC

from app.paper.engine import (
    paper_engine,
    PaperTradingEngine,
    PositionNotFoundError,
    FEE_RATE_BUY_KR,
    FEE_RATE_SELL_KR,
    TRANSACTION_TAX_KR,
    SLIPPAGE,
)
from app.risk.manager import RiskViolation
from app.risk.state import risk_state


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _fresh_portfolio(db):
    """Ensure a clean paper portfolio exists for the test."""
    from sqlalchemy import delete
    from app.models.portfolio import Portfolio
    from app.models.position import Position
    from app.models.order import Order
    from app.models.trade import Trade, Execution

    # Clear all paper trading state
    await db.execute(delete(Execution))
    await db.execute(delete(Trade))
    await db.execute(delete(Order))
    await db.execute(delete(Position))
    await db.execute(delete(Portfolio))
    await db.commit()

    engine = PaperTradingEngine()
    portfolio = await engine.initialize_portfolio(db)
    return engine, portfolio


# ---------------------------------------------------------------------------
# Portfolio initialisation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_initialize_creates_portfolio(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    assert portfolio.id is not None
    assert portfolio.is_paper is True
    assert portfolio.cash_balance == pytest.approx(1_000_000.0)
    assert portfolio.initial_capital == pytest.approx(1_000_000.0)


@pytest.mark.asyncio
async def test_initialize_is_idempotent(db_session):
    engine, p1 = await _fresh_portfolio(db_session)
    p2 = await engine.initialize_portfolio(db_session)
    assert p1.id == p2.id  # same row reused


# ---------------------------------------------------------------------------
# Buy order
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_buy_order_reduces_cash(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    orig_orders = risk_state.recent_orders[:]
    risk_state.recent_orders = []
    try:
        result = await engine.submit_order(
            symbol="AAPL",
            market="US",
            side="buy",
            quantity=Decimal("10"),
            current_price=Decimal("150.00"),
            strategy_type="swing",
            db=db_session,
            skip_market_hours=True,
        )
        assert result["status"] == "filled"
        assert result["side"] == "buy"
        assert result["fill_price"] == pytest.approx(float(Decimal("150.00") * (1 + SLIPPAGE)), rel=1e-4)
        # Cash reduced
        assert result["cash_balance"] < 1_000_000.0
    finally:
        risk_state.recent_orders = orig_orders


@pytest.mark.asyncio
async def test_buy_creates_position(db_session):
    from sqlalchemy import select
    from app.models.position import Position

    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []
    await engine.submit_order(
        symbol="005930",
        market="KR",
        side="buy",
        quantity=Decimal("3"),              # 3 × 80,000 = 240,000 KRW < 300k longterm limit
        current_price=Decimal("80000"),
        strategy_type="longterm",
        db=db_session,
        skip_market_hours=True,
    )
    result = await db_session.execute(
        select(Position).where(Position.symbol == "005930")
    )
    pos = result.scalar_one_or_none()
    assert pos is not None
    assert float(pos.quantity) == pytest.approx(3.0)
    assert float(pos.avg_entry_price) == pytest.approx(
        float(Decimal("80000") * (1 + SLIPPAGE)), rel=1e-4
    )


@pytest.mark.asyncio
async def test_buy_creates_order_record(db_session):
    from sqlalchemy import select
    from app.models.order import Order

    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []
    await engine.submit_order(
        symbol="MSFT",
        market="US",
        side="buy",
        quantity=Decimal("3"),
        current_price=Decimal("200.00"),
        strategy_type="swing",
        db=db_session,
        skip_market_hours=True,
    )
    result = await db_session.execute(
        select(Order).where(Order.symbol == "MSFT", Order.status == "filled")
    )
    order = result.scalar_one_or_none()
    assert order is not None
    assert order.side == "buy"
    assert float(order.quantity) == 3.0
    assert order.is_paper is True


@pytest.mark.asyncio
async def test_buy_applies_kr_fee_and_slippage(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    price = Decimal("100000")
    qty = Decimal("1")
    result = await engine.submit_order(
        symbol="KAKAO",
        market="KR",
        side="buy",
        quantity=qty,
        current_price=price,
        strategy_type="day",
        db=db_session,
        skip_market_hours=True,
    )
    expected_fill = price * (1 + SLIPPAGE)
    expected_fee = expected_fill * qty * FEE_RATE_BUY_KR
    assert result["fill_price"] == pytest.approx(float(expected_fill), rel=1e-6)
    assert result["fee"] == pytest.approx(float(expected_fee), rel=1e-4)


# ---------------------------------------------------------------------------
# Sell order
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sell_increases_cash_and_records_pnl(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    # Open position first
    await engine.submit_order(
        symbol="AAPL", market="US", side="buy",
        quantity=Decimal("10"), current_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    cash_after_buy = float(
        (await engine.get_portfolio(db_session)).cash_balance
    )

    risk_state.recent_orders = []  # reset duplicate window
    result = await engine.submit_order(
        symbol="AAPL", market="US", side="sell",
        quantity=Decimal("10"), current_price=Decimal("110.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    assert result["status"] == "filled"
    assert result["realized_pnl"] is not None
    # Cash should have increased from sell proceeds
    assert result["cash_balance"] > cash_after_buy


@pytest.mark.asyncio
async def test_sell_applies_kr_tax(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="SAMSUNG", market="KR", side="buy",
        quantity=Decimal("2"), current_price=Decimal("80000"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    risk_state.recent_orders = []

    price = Decimal("80000")
    qty = Decimal("2")
    result = await engine.submit_order(
        symbol="SAMSUNG", market="KR", side="sell",
        quantity=qty, current_price=price,
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    expected_fill = price * (1 - SLIPPAGE)
    expected_fee_rate = FEE_RATE_SELL_KR + TRANSACTION_TAX_KR
    expected_fee = expected_fill * qty * expected_fee_rate
    assert result["fee"] == pytest.approx(float(expected_fee), rel=1e-4)


@pytest.mark.asyncio
async def test_sell_without_position_raises(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    with pytest.raises(PositionNotFoundError):
        await engine.submit_order(
            symbol="NOPOS", market="US", side="sell",
            quantity=Decimal("1"), current_price=Decimal("50.00"),
            strategy_type="swing", db=db_session, skip_market_hours=True,
        )


@pytest.mark.asyncio
async def test_sell_updates_risk_state_pnl(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []
    orig_daily = risk_state.daily_pnl
    risk_state.daily_pnl = Decimal("0")

    await engine.submit_order(
        symbol="GOOG", market="US", side="buy",
        quantity=Decimal("1"), current_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="GOOG", market="US", side="sell",
        quantity=Decimal("1"), current_price=Decimal("120.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    # P&L should be positive (sold higher)
    assert risk_state.get_daily_pnl() > Decimal("0")
    risk_state.daily_pnl = orig_daily


# ---------------------------------------------------------------------------
# Adding to an existing position (avg entry price)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_add_to_position_uses_weighted_avg(db_session):
    from sqlalchemy import select
    from app.models.position import Position

    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="AMZN", market="US", side="buy",
        quantity=Decimal("2"), current_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="AMZN", market="US", side="buy",
        quantity=Decimal("2"), current_price=Decimal("120.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )

    result = await db_session.execute(
        select(Position).where(Position.symbol == "AMZN")
    )
    pos = result.scalar_one()
    # Total qty = 4; avg entry should be between 100 and 120 (with slippage)
    assert float(pos.quantity) == pytest.approx(4.0)
    # Both fills include slippage; avg should be between fill1 and fill2
    fill1 = float(Decimal("100.00") * (1 + SLIPPAGE))
    fill2 = float(Decimal("120.00") * (1 + SLIPPAGE))
    expected_avg = (fill1 * 2 + fill2 * 2) / 4
    assert float(pos.avg_entry_price) == pytest.approx(expected_avg, rel=1e-4)


# ---------------------------------------------------------------------------
# Risk gate integration
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_emergency_stop_blocks_paper_order(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.emergency_stop = True
    risk_state.emergency_stop_reason = "test"

    try:
        with pytest.raises(RiskViolation, match="Emergency stop"):
            await engine.submit_order(
                symbol="AAPL", market="US", side="buy",
                quantity=Decimal("1"), current_price=Decimal("150.00"),
                strategy_type="swing", db=db_session, skip_market_hours=True,
            )
    finally:
        risk_state.emergency_stop = False
        risk_state.emergency_stop_reason = ""
        risk_state.emergency_stop_at = None


@pytest.mark.asyncio
async def test_insufficient_cash_blocks_buy(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    with pytest.raises(RiskViolation, match="[Ii]nsufficient|Need .* have"):
        await engine.submit_order(
            symbol="EXPENSIVESTOCK", market="US", side="buy",
            quantity=Decimal("100000"),   # 100k × 1000 → way more than 1M available
            current_price=Decimal("1000.00"),
            strategy_type="manual",       # "manual" skips per-strategy allocation check
            db=db_session, skip_market_hours=True,
        )


@pytest.mark.asyncio
async def test_strategy_allocation_limit(db_session):
    """Buy enough swing positions to fill the 30% allocation bucket."""
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    # 1M KRW * 30% = 300,000. Buy two positions totalling > 300,000
    # First big buy (should succeed: ~290,000)
    await engine.submit_order(
        symbol="STOCK1", market="KR", side="buy",
        quantity=Decimal("3"),
        current_price=Decimal("90000"),   # 270,000 KRW → within 300k
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    risk_state.recent_orders = []

    # Second buy that would push total over 300k
    with pytest.raises(RiskViolation, match="allocation"):
        await engine.submit_order(
            symbol="STOCK2", market="KR", side="buy",
            quantity=Decimal("2"),
            current_price=Decimal("80000"),   # 160,000 → 270k + 160k = 430k > 300k
            strategy_type="swing", db=db_session, skip_market_hours=True,
        )


# ---------------------------------------------------------------------------
# Limit order logic
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_limit_buy_fills_when_price_at_or_below_limit(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    result = await engine.submit_order(
        symbol="LTBUY", market="US", side="buy",
        quantity=Decimal("1"), current_price=Decimal("99.00"),
        order_type="limit", limit_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    assert result["status"] == "filled"
    assert result["fill_price"] == pytest.approx(100.0)  # limit price, no slippage


@pytest.mark.asyncio
async def test_limit_buy_rejected_when_price_above_limit(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    result = await engine.submit_order(
        symbol="LTREJ", market="US", side="buy",
        quantity=Decimal("1"), current_price=Decimal("105.00"),
        order_type="limit", limit_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    assert result["status"] == "rejected"


# ---------------------------------------------------------------------------
# Close position endpoint
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_close_position(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="CLOSEME", market="US", side="buy",
        quantity=Decimal("5"), current_price=Decimal("50.00"),
        strategy_type="day", db=db_session, skip_market_hours=True,
    )
    risk_state.recent_orders = []

    result = await engine.close_position(
        symbol="CLOSEME",
        current_price=Decimal("55.00"),
        db=db_session,
        skip_market_hours=True,
    )
    assert result["status"] == "filled"
    assert result["side"] == "sell"


@pytest.mark.asyncio
async def test_close_nonexistent_position_raises(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)

    with pytest.raises(PositionNotFoundError):
        await engine.close_position(
            symbol="NOSUCHPOS",
            current_price=Decimal("100.00"),
            db=db_session,
            skip_market_hours=True,
        )


# ---------------------------------------------------------------------------
# Status snapshot
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_status_no_portfolio(db_session):
    from sqlalchemy import delete
    from app.models.portfolio import Portfolio as P
    await db_session.execute(delete(P))
    await db_session.commit()

    engine = PaperTradingEngine()
    status = await engine.get_status(db_session)
    assert status["portfolio"] is None
    assert status["positions"] == []


@pytest.mark.asyncio
async def test_status_with_open_position(db_session):
    engine, portfolio = await _fresh_portfolio(db_session)
    risk_state.recent_orders = []

    await engine.submit_order(
        symbol="STATUSTEST", market="US", side="buy",
        quantity=Decimal("3"), current_price=Decimal("100.00"),
        strategy_type="swing", db=db_session, skip_market_hours=True,
    )
    status = await engine.get_status(db_session)
    assert status["portfolio"]["cash_balance"] < 1_000_000.0
    assert len(status["positions"]) == 1
    assert status["positions"][0]["symbol"] == "STATUSTEST"
    assert len(status["recent_orders"]) >= 1


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_start_endpoint(client):
    response = await client.post("/paper/start")
    assert response.status_code == 200
    data = response.json()
    assert "portfolio_id" in data
    assert data["status"] == "started"
    assert "allocation" in data


@pytest.mark.asyncio
async def test_stop_endpoint(client):
    response = await client.post("/paper/stop")
    assert response.status_code == 200
    assert response.json()["status"] == "stopped"


@pytest.mark.asyncio
async def test_status_endpoint(client):
    await client.post("/paper/start")
    response = await client.get("/paper/status")
    assert response.status_code == 200
    data = response.json()
    assert "portfolio" in data
    assert "positions" in data
    assert "recent_orders" in data
    assert "pnl" in data


@pytest.mark.asyncio
async def test_order_endpoint_buy(client):
    await client.post("/paper/start")
    risk_state.recent_orders = []
    response = await client.post("/paper/order", json={
        "symbol": "TSLA",
        "market": "US",
        "side": "buy",
        "quantity": 1,
        "current_price": 200.0,
        "strategy_type": "swing",
        "skip_market_hours": True,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "filled"
    assert data["side"] == "buy"


@pytest.mark.asyncio
async def test_order_endpoint_invalid_side(client):
    await client.post("/paper/start")
    response = await client.post("/paper/order", json={
        "symbol": "AAPL",
        "market": "US",
        "side": "short",   # invalid
        "quantity": 1,
        "current_price": 150.0,
        "strategy_type": "swing",
        "skip_market_hours": True,
    })
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_order_endpoint_limit_order(client):
    await client.post("/paper/start")
    risk_state.recent_orders = []
    response = await client.post("/paper/order", json={
        "symbol": "NVDA",
        "market": "US",
        "side": "buy",
        "quantity": 1,
        "current_price": 95.0,     # below limit → fills
        "order_type": "limit",
        "limit_price": 100.0,
        "strategy_type": "day",
        "skip_market_hours": True,
    })
    assert response.status_code == 200
    assert response.json()["status"] == "filled"


@pytest.mark.asyncio
async def test_close_position_endpoint(client):
    await client.post("/paper/start")
    risk_state.recent_orders = []
    await client.post("/paper/order", json={
        "symbol": "ENDTEST",
        "market": "US",
        "side": "buy",
        "quantity": 2,
        "current_price": 50.0,
        "strategy_type": "day",
        "skip_market_hours": True,
    })
    risk_state.recent_orders = []
    response = await client.post(
        "/paper/close/ENDTEST",
        params={"current_price": 55.0, "skip_market_hours": True},
    )
    assert response.status_code == 200
    assert response.json()["side"] == "sell"


@pytest.mark.asyncio
async def test_close_nonexistent_position_endpoint(client):
    await client.post("/paper/start")
    response = await client.post(
        "/paper/close/NOSUCHSYMBOL",
        params={"current_price": 100.0},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_run_strategies_requires_started_engine(client):
    paper_engine.is_running = False
    response = await client.post("/paper/run-strategies", json={
        "watchlist": ["AAPL"],
        "market": "US",
    })
    assert response.status_code == 400
    paper_engine.is_running = False
