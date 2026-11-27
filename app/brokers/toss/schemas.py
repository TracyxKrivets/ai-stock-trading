"""Pydantic models matching the Toss Securities OpenAPI response shapes."""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel


# --- Auth ---

class TokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int  # seconds, typically 86400


# --- Prices ---

class PriceResponse(BaseModel):
    symbol: str
    price: float
    openPrice: Optional[float] = None
    highPrice: Optional[float] = None
    lowPrice: Optional[float] = None
    previousClosePrice: Optional[float] = None
    changeRate: Optional[float] = None        # e.g. 0.0123 = +1.23%
    changeType: Optional[str] = None          # RISE | FALL | EVEN
    volume: Optional[int] = None
    tradingValue: Optional[float] = None
    timestamp: Optional[datetime] = None


# --- Candles ---

class Candle(BaseModel):
    timestamp: datetime
    openPrice: float
    highPrice: float
    lowPrice: float
    closePrice: float
    volume: int
    tradingValue: Optional[float] = None


class CandlePageResponse(BaseModel):
    candles: list[Candle]
    nextBefore: Optional[str] = None  # pagination cursor (ISO 8601)


# --- Order Book ---

class OrderBookLevel(BaseModel):
    price: float
    quantity: int


class OrderBookResponse(BaseModel):
    symbol: str
    asks: list[OrderBookLevel]
    bids: list[OrderBookLevel]
    timestamp: Optional[datetime] = None


# --- Stock Info ---

class StockInfo(BaseModel):
    symbol: str
    name: str
    market: str            # KOSPI | KOSDAQ | NYSE | NASDAQ | AMEX
    currency: str          # KRW | USD
    securityType: Optional[str] = None
    status: Optional[str] = None


class ListedStock(BaseModel):
    symbol: str
    name: str
    market: str
    securityType: Optional[str] = None
    isinCode: Optional[str] = None


# --- Exchange Rate ---

class ExchangeRateResponse(BaseModel):
    baseCurrency: str
    quoteCurrency: str
    rate: float
    midRate: Optional[float] = None
    rateChangeType: Optional[str] = None  # RISE | FALL | EVEN
    validFrom: Optional[datetime] = None
    validUntil: Optional[datetime] = None


# --- Market Calendar ---

class MarketSession(BaseModel):
    openTime: Optional[str] = None
    closeTime: Optional[str] = None
    isOpen: Optional[bool] = None


class KrMarketCalendarResponse(BaseModel):
    date: str
    today: Optional[MarketSession] = None
    previousBusinessDay: Optional[str] = None
    nextBusinessDay: Optional[str] = None


# --- Account ---

class AccountInfo(BaseModel):
    accountSeq: str
    accountNumber: Optional[str] = None
    accountName: Optional[str] = None
    currency: Optional[str] = None


# --- Assets (holdings) ---

class AssetHolding(BaseModel):
    symbol: str
    name: Optional[str] = None
    quantity: float
    purchasePrice: float
    currentPrice: Optional[float] = None
    evaluationAmount: Optional[float] = None
    unrealizedPnl: Optional[float] = None
    unrealizedPnlRate: Optional[float] = None


# --- Price Limits ---

class PriceLimitResponse(BaseModel):
    symbol: str
    upperLimitPrice: float
    lowerLimitPrice: float
