from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.services.market_data import get_current_prices, get_candles
from app.brokers.toss.client import toss_client, TossNotConfiguredError, TossAPIError

router = APIRouter()


@router.get("/prices", tags=["Prices"])
async def get_prices(
    symbols: str = Query(..., description="Comma-separated symbols, e.g. 005930,AAPL"),
    db: AsyncSession = Depends(get_db),
):
    """Current stock prices for one or more symbols."""
    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not symbol_list:
        raise HTTPException(status_code=400, detail="At least one symbol is required")
    if len(symbol_list) > 200:
        raise HTTPException(status_code=400, detail="Maximum 200 symbols per request")

    prices = await get_current_prices(symbol_list)
    return {
        "count": len(prices),
        "prices": [
            {
                "symbol": p.symbol,
                "price": p.price,
                "open": p.openPrice,
                "high": p.highPrice,
                "low": p.lowPrice,
                "previous_close": p.previousClosePrice,
                "change_rate": p.changeRate,
                "change_type": p.changeType,
                "volume": p.volume,
                "timestamp": p.timestamp.isoformat() if p.timestamp else None,
            }
            for p in prices
        ],
    }


@router.get("/prices/exchange-rate", tags=["Prices"])
async def get_exchange_rate():
    """Current USD/KRW exchange rate."""
    try:
        rate = await toss_client.get_exchange_rate(base_currency="USD", quote_currency="KRW")
        return {
            "base": rate.baseCurrency,
            "quote": rate.quoteCurrency,
            "rate": rate.rate,
            "mid_rate": rate.midRate,
            "change_type": rate.rateChangeType,
            "valid_from": rate.validFrom.isoformat() if rate.validFrom else None,
            "valid_until": rate.validUntil.isoformat() if rate.validUntil else None,
        }
    except TossNotConfiguredError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TossAPIError as e:
        raise HTTPException(status_code=502, detail=f"Toss API error: {e.message}")


@router.get("/prices/candles", tags=["Prices"])
async def get_candle_data(
    symbol: str = Query(..., description="Stock symbol"),
    interval: str = Query("1d", description="Timeframe: 1m, 5m, 15m, 1h, 4h, 1d"),
    count: int = Query(100, ge=1, le=500, description="Number of candles"),
    db: AsyncSession = Depends(get_db),
):
    """
    Historical OHLCV candles.
    Native intervals from Toss API: 1m, 1d.
    Aggregated intervals (computed from 1m data): 5m, 15m, 1h, 4h.
    """
    try:
        candles = await get_candles(symbol.upper(), interval, count, db=db)
        return {
            "symbol": symbol.upper(),
            "interval": interval,
            "count": len(candles),
            "candles": [
                {
                    "timestamp": c["timestamp"].isoformat() if hasattr(c["timestamp"], "isoformat") else str(c["timestamp"]),
                    "open": c["open"],
                    "high": c["high"],
                    "low": c["low"],
                    "close": c["close"],
                    "volume": c["volume"],
                }
                for c in candles
            ],
        }
    except TossNotConfiguredError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TossAPIError as e:
        raise HTTPException(status_code=502, detail=f"Toss API error: {e.message}")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/prices/orderbook", tags=["Prices"])
async def get_orderbook(symbol: str = Query(..., description="Stock symbol")):
    """Bid/ask order book depth."""
    try:
        ob = await toss_client.get_orderbook(symbol.upper())
        return {
            "symbol": ob.symbol,
            "timestamp": ob.timestamp.isoformat() if ob.timestamp else None,
            "asks": [{"price": l.price, "quantity": l.quantity} for l in ob.asks],
            "bids": [{"price": l.price, "quantity": l.quantity} for l in ob.bids],
        }
    except TossNotConfiguredError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except TossAPIError as e:
        raise HTTPException(status_code=502, detail=f"Toss API error: {e.message}")
