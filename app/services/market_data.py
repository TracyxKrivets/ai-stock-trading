"""
Market data service — sits between API endpoints and the Toss broker client.
Responsibilities:
  - Fetch and cache prices / candles
  - Persist candles to the database
  - Aggregate 1m candles into 5m / 15m / 1h timeframes
  - Provide market status (is KR market open right now?)
"""
import asyncio
import pandas as pd
import structlog
from datetime import datetime, UTC, timedelta
from decimal import Decimal
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from app.brokers.toss.client import toss_client, TossNotConfiguredError, TossAPIError, ALL_MARKETS
from app.brokers.toss.schemas import Candle, PriceResponse
from app.models.market_data import MarketData
from app.models.asset import Asset

log = structlog.get_logger()

# In-memory price cache (symbol → PriceResponse, expires after 10 seconds)
_price_cache: dict[str, tuple[PriceResponse, float]] = {}
_PRICE_CACHE_TTL = 10.0  # seconds

# KR market hours (KST = UTC+9)
KR_MARKET_OPEN_HOUR_UTC = 0    # 09:00 KST = 00:00 UTC
KR_MARKET_CLOSE_HOUR_UTC = 6   # 15:30 KST = 06:30 UTC

# US market hours (ET, approximate — does not account for DST)
US_MARKET_OPEN_HOUR_UTC = 14   # 09:30 ET = 14:30 UTC (EST)
US_MARKET_CLOSE_HOUR_UTC = 21  # 16:00 ET = 21:00 UTC (EST)


# ---------------------------------------------------------------------------
# Timeframe aggregation
# ---------------------------------------------------------------------------

AGGREGATABLE_INTERVALS = {"5m", "15m", "1h", "4h"}


def aggregate_candles(candles_1m: list[Candle], target_interval: str) -> list[dict]:
    """
    Aggregate 1-minute candles into a coarser timeframe.
    candles_1m must be in ascending time order.
    Returns list of OHLCV dicts.
    """
    if not candles_1m:
        return []

    interval_map = {"5m": "5min", "15m": "15min", "1h": "1h", "4h": "4h"}
    if target_interval not in interval_map:
        raise ValueError(f"Cannot aggregate to '{target_interval}'. Supported: {list(interval_map)}")

    rows = [
        {
            "timestamp": c.timestamp,
            "open": c.openPrice,
            "high": c.highPrice,
            "low": c.lowPrice,
            "close": c.closePrice,
            "volume": c.volume,
        }
        for c in candles_1m
    ]
    df = pd.DataFrame(rows).set_index("timestamp")
    df.index = pd.to_datetime(df.index, utc=True)

    rule = interval_map[target_interval]
    agg = df.resample(rule).agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna()

    return [
        {
            "timestamp": ts.to_pydatetime(),
            "open": row["open"],
            "high": row["high"],
            "low": row["low"],
            "close": row["close"],
            "volume": int(row["volume"]),
        }
        for ts, row in agg.iterrows()
    ]


# ---------------------------------------------------------------------------
# Market hours
# ---------------------------------------------------------------------------

def is_kr_market_open() -> bool:
    now = datetime.now(UTC)
    weekday = now.weekday()  # 0=Monday, 6=Sunday
    if weekday >= 5:
        return False
    hour = now.hour
    minute = now.minute
    # 00:00–06:30 UTC (09:00–15:30 KST)
    if hour < KR_MARKET_OPEN_HOUR_UTC:
        return False
    if hour > KR_MARKET_CLOSE_HOUR_UTC:
        return False
    if hour == KR_MARKET_CLOSE_HOUR_UTC and minute >= 30:
        return False
    return True


def is_us_market_open() -> bool:
    now = datetime.now(UTC)
    weekday = now.weekday()
    if weekday >= 5:
        return False
    hour = now.hour
    minute = now.minute
    # 14:30–21:00 UTC (09:30–16:00 ET, approximate EST)
    if hour < US_MARKET_OPEN_HOUR_UTC:
        return False
    if hour == US_MARKET_OPEN_HOUR_UTC and minute < 30:
        return False
    if hour >= US_MARKET_CLOSE_HOUR_UTC:
        return False
    return True


# ---------------------------------------------------------------------------
# Price fetching
# ---------------------------------------------------------------------------

async def get_current_prices(symbols: list[str]) -> list[PriceResponse]:
    """
    Fetch current prices with a short in-memory cache.
    Returns cached results for symbols that are still fresh.
    """
    import time
    now = time.time()
    to_fetch: list[str] = []
    cached: list[PriceResponse] = []

    for sym in symbols:
        entry = _price_cache.get(sym)
        if entry and (now - entry[1]) < _PRICE_CACHE_TTL:
            cached.append(entry[0])
        else:
            to_fetch.append(sym)

    if to_fetch:
        try:
            fresh = await toss_client.get_prices(to_fetch)
            for price in fresh:
                _price_cache[price.symbol] = (price, now)
            cached.extend(fresh)
        except TossNotConfiguredError:
            log.warning("Toss API not configured — returning empty prices")
        except TossAPIError as e:
            log.error("Failed to fetch prices", error=str(e), symbols=to_fetch)

    return cached


# ---------------------------------------------------------------------------
# Candle fetching & storage
# ---------------------------------------------------------------------------

async def get_candles(
    symbol: str,
    interval: str,
    count: int = 100,
    db: Optional[AsyncSession] = None,
    use_cache: bool = True,
) -> list[dict]:
    """
    Fetch candles for a symbol.
    - For native intervals (1m, 1d): call Toss API directly.
    - For derived intervals (5m, 15m, 1h, 4h): fetch 1m candles and aggregate.
    - If db is provided, persist fetched candles.
    - If use_cache=True, check DB first before hitting the API.
    """
    native_intervals = {"1m", "1d"}

    if interval in native_intervals:
        return await _fetch_and_store_candles(symbol, interval, count, db, use_cache)

    if interval in AGGREGATABLE_INTERVALS:
        # Need enough 1m candles to build the target interval
        interval_minutes = {"5m": 5, "15m": 15, "1h": 60, "4h": 240}
        minutes = interval_minutes[interval]
        raw_count = min(count * minutes + minutes, 2000)  # fetch a bit extra
        raw_candles_dicts = await _fetch_and_store_candles(symbol, "1m", raw_count, db, use_cache)
        # Convert dicts back to Candle objects for aggregation
        candles_1m = [
            Candle(
                timestamp=c["timestamp"],
                openPrice=c["open"],
                highPrice=c["high"],
                lowPrice=c["low"],
                closePrice=c["close"],
                volume=c["volume"],
            )
            for c in sorted(raw_candles_dicts, key=lambda x: x["timestamp"])
        ]
        aggregated = aggregate_candles(candles_1m, interval)
        return aggregated[-count:]

    raise ValueError(f"Unsupported interval '{interval}'. Use: 1m, 5m, 15m, 1h, 4h, 1d")


async def _fetch_and_store_candles(
    symbol: str,
    interval: str,
    count: int,
    db: Optional[AsyncSession],
    use_cache: bool,
) -> list[dict]:
    """Fetch from DB cache first, then fill from API if needed."""
    if db and use_cache:
        cached = await _load_candles_from_db(db, symbol, interval, count)
        if len(cached) >= count:
            return cached[-count:]

    try:
        raw = await toss_client.get_candles_all(symbol, interval, max_count=count)
        candles = sorted(raw, key=lambda c: c.timestamp)
        if db:
            await _store_candles(db, symbol, interval, candles)
        return [
            {
                "timestamp": c.timestamp,
                "open": c.openPrice,
                "high": c.highPrice,
                "low": c.lowPrice,
                "close": c.closePrice,
                "volume": c.volume,
            }
            for c in candles[-count:]
        ]
    except TossNotConfiguredError:
        log.warning("Toss API not configured — returning empty candles")
        return []
    except TossAPIError as e:
        log.error("Failed to fetch candles", symbol=symbol, interval=interval, error=str(e))
        return []


async def _load_candles_from_db(
    db: AsyncSession, symbol: str, interval: str, count: int
) -> list[dict]:
    stmt = (
        select(MarketData)
        .where(and_(MarketData.symbol == symbol, MarketData.timeframe == interval))
        .order_by(MarketData.timestamp.desc())
        .limit(count)
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()
    return [
        {
            "timestamp": r.timestamp,
            "open": float(r.open),
            "high": float(r.high),
            "low": float(r.low),
            "close": float(r.close),
            "volume": r.volume,
        }
        for r in sorted(rows, key=lambda x: x.timestamp)
    ]


async def _store_candles(db: AsyncSession, symbol: str, interval: str, candles: list[Candle]):
    """Upsert candles into market_data table (skip duplicates)."""
    for c in candles:
        existing = await db.execute(
            select(MarketData).where(
                and_(
                    MarketData.symbol == symbol,
                    MarketData.timeframe == interval,
                    MarketData.timestamp == c.timestamp,
                )
            )
        )
        if existing.scalar_one_or_none() is None:
            db.add(MarketData(
                symbol=symbol,
                market=_infer_market(symbol),
                timeframe=interval,
                timestamp=c.timestamp,
                open=Decimal(str(c.openPrice)),
                high=Decimal(str(c.highPrice)),
                low=Decimal(str(c.lowPrice)),
                close=Decimal(str(c.closePrice)),
                volume=c.volume,
            ))
    await db.commit()


def _infer_market(symbol: str) -> str:
    """Very basic heuristic — proper mapping done when stock info is loaded."""
    return "KR" if symbol.endswith((".KS", ".KQ")) or symbol.isdigit() else "US"


# ---------------------------------------------------------------------------
# Asset / symbol sync
# ---------------------------------------------------------------------------

async def sync_assets_from_toss(db: AsyncSession, market: str = "KOSPI"):
    """
    Fetch the full listed stock universe for a market and upsert into the assets table.
    Call this once at startup or on demand.
    """
    try:
        stocks = await toss_client.get_all_stocks(market)
        currency = "KRW" if market in ["KOSPI", "KOSDAQ"] else "USD"
        market_short = "KR" if market in ["KOSPI", "KOSDAQ"] else "US"

        for s in stocks:
            existing = await db.execute(select(Asset).where(Asset.symbol == s.symbol))
            asset = existing.scalar_one_or_none()
            if asset is None:
                db.add(Asset(
                    symbol=s.symbol,
                    name=s.name,
                    market=market_short,
                    asset_type=(s.securityType or "stock").lower(),
                    currency=currency,
                    is_active=True,
                ))
        await db.commit()
        log.info("Assets synced from Toss", market=market, count=len(stocks))
    except TossNotConfiguredError:
        log.warning("Toss API not configured — skipping asset sync")
    except TossAPIError as e:
        log.error("Asset sync failed", market=market, error=str(e))
