"""
Milestone 2 tests — market data service, candle aggregation, market hours.
These tests do NOT require a live Toss API connection.
"""
import pytest
from datetime import datetime, UTC, timedelta
from unittest.mock import AsyncMock, patch, MagicMock
from app.services.market_data import (
    aggregate_candles,
    is_kr_market_open,
    is_us_market_open,
    get_current_prices,
)
from app.brokers.toss.schemas import Candle, PriceResponse
from app.brokers.toss.client import TossNotConfiguredError


# ---------------------------------------------------------------------------
# Candle aggregation tests (no network)
# ---------------------------------------------------------------------------

def _make_candles(n: int, start: datetime, interval_minutes: int = 1) -> list[Candle]:
    candles = []
    for i in range(n):
        ts = start + timedelta(minutes=i * interval_minutes)
        candles.append(Candle(
            timestamp=ts,
            openPrice=1000.0 + i,
            highPrice=1010.0 + i,
            lowPrice=990.0 + i,
            closePrice=1005.0 + i,
            volume=1000 + i * 10,
        ))
    return candles


def test_aggregate_candles_5m():
    start = datetime(2024, 1, 2, 9, 0, 0, tzinfo=UTC)
    candles = _make_candles(10, start)
    result = aggregate_candles(candles, "5m")
    assert len(result) == 2
    # First bar covers minutes 0-4
    assert result[0]["open"] == candles[0].openPrice
    assert result[0]["high"] == max(c.highPrice for c in candles[:5])
    assert result[0]["low"] == min(c.lowPrice for c in candles[:5])
    assert result[0]["close"] == candles[4].closePrice
    assert result[0]["volume"] == sum(c.volume for c in candles[:5])


def test_aggregate_candles_1h():
    start = datetime(2024, 1, 2, 9, 0, 0, tzinfo=UTC)
    candles = _make_candles(120, start)
    result = aggregate_candles(candles, "1h")
    assert len(result) == 2


def test_aggregate_candles_empty():
    result = aggregate_candles([], "5m")
    assert result == []


def test_aggregate_candles_unsupported_interval():
    start = datetime(2024, 1, 2, 9, 0, 0, tzinfo=UTC)
    candles = _make_candles(5, start)
    with pytest.raises(ValueError, match="Cannot aggregate"):
        aggregate_candles(candles, "2d")


# ---------------------------------------------------------------------------
# Market hours tests
# ---------------------------------------------------------------------------

def test_kr_market_open_on_weekday():
    with patch("app.services.market_data.datetime") as mock_dt:
        # Wednesday 09:30 KST = 00:30 UTC
        mock_now = datetime(2024, 1, 3, 0, 30, 0, tzinfo=UTC)  # Wednesday
        mock_dt.now.return_value = mock_now
        assert is_kr_market_open() is True


def test_kr_market_closed_on_weekend():
    with patch("app.services.market_data.datetime") as mock_dt:
        mock_now = datetime(2024, 1, 6, 1, 0, 0, tzinfo=UTC)  # Saturday
        mock_dt.now.return_value = mock_now
        assert is_kr_market_open() is False


def test_us_market_open_on_weekday():
    with patch("app.services.market_data.datetime") as mock_dt:
        mock_now = datetime(2024, 1, 3, 15, 0, 0, tzinfo=UTC)  # Wednesday 15:00 UTC
        mock_dt.now.return_value = mock_now
        assert is_us_market_open() is True


def test_us_market_closed_before_open():
    with patch("app.services.market_data.datetime") as mock_dt:
        mock_now = datetime(2024, 1, 3, 13, 0, 0, tzinfo=UTC)  # 13:00 UTC = before 14:30
        mock_dt.now.return_value = mock_now
        assert is_us_market_open() is False


# ---------------------------------------------------------------------------
# get_current_prices — mock TossAPIError gracefully
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_get_prices_not_configured_returns_empty():
    with patch("app.services.market_data.toss_client") as mock_client:
        mock_client.get_prices = AsyncMock(side_effect=TossNotConfiguredError("No keys"))
        result = await get_current_prices(["005930"])
        assert result == []


@pytest.mark.asyncio
async def test_get_prices_returns_data():
    fake_price = PriceResponse(symbol="005930", price=75000.0, volume=1000000)
    with patch("app.services.market_data.toss_client") as mock_client:
        mock_client.get_prices = AsyncMock(return_value=[fake_price])
        result = await get_current_prices(["005930"])
        assert len(result) == 1
        assert result[0].symbol == "005930"
        assert result[0].price == 75000.0


# ---------------------------------------------------------------------------
# API endpoint integration tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_prices_endpoint_missing_symbol(client):
    response = await client.get("/prices")
    assert response.status_code == 422  # validation error — symbols required


@pytest.mark.asyncio
async def test_prices_endpoint_not_configured(client):
    import app.services.market_data as svc
    svc._price_cache.clear()  # clear in-memory cache from previous tests
    with patch("app.services.market_data.toss_client") as mock_client:
        mock_client.get_prices = AsyncMock(side_effect=TossNotConfiguredError("No keys"))
        response = await client.get("/prices?symbols=NOCACHE_SYM")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 0  # gracefully returns empty


@pytest.mark.asyncio
async def test_markets_endpoint_returns_two_markets(client):
    with patch("app.services.market_data.toss_client") as mock_client:
        mock_client.get_kr_market_calendar = AsyncMock(side_effect=TossNotConfiguredError("No keys"))
        response = await client.get("/markets")
        assert response.status_code == 200
        data = response.json()
        assert len(data["markets"]) == 2
        ids = {m["id"] for m in data["markets"]}
        assert ids == {"KR", "US"}


@pytest.mark.asyncio
async def test_candles_endpoint_unsupported_interval(client):
    response = await client.get("/prices/candles?symbol=005930&interval=99h")
    assert response.status_code in (400, 503)
