"""
Toss Securities Open API client.

Official docs: https://developers.tossinvest.com/docs
OpenAPI spec:  https://openapi.tossinvest.com/openapi-docs/latest/openapi.json

Authentication: OAuth2 Client Credentials (POST /oauth2/token)
Token TTL:      86400 seconds (24 hours), auto-refreshed
Real-time:      WebSocket at wss://openapi-ws.tossinvest.com (future milestone)

IMPORTANT: This client is READ-ONLY for market data.
           Order endpoints exist in the API but are NEVER called from paper trading.
           Paper orders are simulated entirely within our own engine.
"""
import time
import asyncio
import structlog
from typing import Optional
from httpx import AsyncClient, HTTPStatusError, RequestError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from app.config import settings
from app.brokers.toss.schemas import (
    TokenResponse, PriceResponse, CandlePageResponse, Candle,
    OrderBookResponse, StockInfo, ListedStock, ExchangeRateResponse,
    KrMarketCalendarResponse, AccountInfo, AssetHolding, PriceLimitResponse,
)

log = structlog.get_logger()

TOSS_BASE_URL = "https://openapi.tossinvest.com"

# Supported markets exactly as named in the Toss API
MARKETS_KR = ["KOSPI", "KOSDAQ"]
MARKETS_US = ["NYSE", "NASDAQ", "AMEX"]
ALL_MARKETS = MARKETS_KR + MARKETS_US

# Candle intervals supported by the Toss API
CANDLE_INTERVALS = {"1m", "1d"}


class TossAPIError(Exception):
    def __init__(self, status_code: int, message: str, endpoint: str = ""):
        self.status_code = status_code
        self.message = message
        self.endpoint = endpoint
        super().__init__(f"Toss API [{status_code}] {endpoint}: {message}")


class TossAuthError(TossAPIError):
    pass


class TossNotConfiguredError(Exception):
    """Raised when API keys are missing from .env"""
    pass


class TossClient:
    """
    Async HTTP client for Toss Securities Open API.
    Thread-safe token management with auto-refresh.
    """

    def __init__(self):
        self._access_token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._token_lock = asyncio.Lock()
        self._client: Optional[AsyncClient] = None

    def _ensure_configured(self):
        if not settings.toss_app_key or not settings.toss_app_secret:
            raise TossNotConfiguredError(
                "Toss API keys are missing. "
                "Open D:\\ai-stock-trading\\.env and fill in TOSS_APP_KEY and TOSS_APP_SECRET. "
                "Get your keys at https://developers.tossinvest.com"
            )

    async def _get_http_client(self) -> AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = AsyncClient(
                base_url=TOSS_BASE_URL,
                timeout=15.0,
                headers={"User-Agent": "ai-stock-trading/1.0"},
            )
        return self._client

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    async def _fetch_token(self) -> TokenResponse:
        """
        POST /oauth2/token — OAuth2 Client Credentials Grant.
        Returns a bearer token valid for 86400 seconds.
        """
        client = await self._get_http_client()
        response = await client.post(
            "/oauth2/token",
            data={
                "grant_type": "client_credentials",
                "client_id": settings.toss_app_key,
                "client_secret": settings.toss_app_secret,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if response.status_code != 200:
            raise TossAuthError(
                response.status_code,
                response.text,
                "/oauth2/token",
            )
        return TokenResponse(**response.json())

    async def _get_token(self) -> str:
        """Return a valid access token, refreshing if expired."""
        async with self._token_lock:
            if time.time() >= self._token_expires_at - 300:  # refresh 5 min early
                self._ensure_configured()
                log.info("Refreshing Toss API access token")
                token_data = await self._fetch_token()
                self._access_token = token_data.access_token
                self._token_expires_at = time.time() + token_data.expires_in
                log.info("Toss API token refreshed", expires_in=token_data.expires_in)
        return self._access_token

    async def _auth_headers(self, account_seq: Optional[str] = None) -> dict:
        token = await self._get_token()
        headers = {"Authorization": f"Bearer {token}"}
        if account_seq:
            headers["X-Tossinvest-Account"] = account_seq
        return headers

    # ------------------------------------------------------------------
    # Internal request helper
    # ------------------------------------------------------------------

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(RequestError),
        reraise=True,
    )
    async def _get(self, path: str, params: dict | None = None, account_seq: str | None = None) -> dict:
        client = await self._get_http_client()
        headers = await self._auth_headers(account_seq)
        response = await client.get(path, params=params, headers=headers)
        if response.status_code == 401:
            # Token may have been invalidated — force refresh and retry once
            async with self._token_lock:
                self._token_expires_at = 0.0
            headers = await self._auth_headers(account_seq)
            response = await client.get(path, params=params, headers=headers)
        if not response.is_success:
            raise TossAPIError(response.status_code, response.text, path)
        return response.json()

    # ------------------------------------------------------------------
    # Market Data
    # ------------------------------------------------------------------

    async def get_prices(self, symbols: list[str]) -> list[PriceResponse]:
        """
        GET /api/v1/prices
        Current prices for up to 200 symbols (comma-separated).
        Works for both KR and US symbols.
        """
        if not symbols:
            return []
        # Toss API accepts at most 200 symbols per request
        results: list[PriceResponse] = []
        for i in range(0, len(symbols), 200):
            batch = symbols[i:i + 200]
            data = await self._get("/api/v1/prices", params={"symbols": ",".join(batch)})
            for item in data:
                try:
                    results.append(PriceResponse(**item))
                except Exception as e:
                    log.warning("Failed to parse price response", item=item, error=str(e))
        return results

    async def get_candles(
        self,
        symbol: str,
        interval: str = "1d",
        count: int = 100,
        before: Optional[str] = None,
    ) -> CandlePageResponse:
        """
        GET /api/v1/candles
        OHLCV candle data.
        interval: "1m" (1-minute) or "1d" (daily) — these are the only two supported.
        count: max 200 per request.
        before: ISO 8601 datetime for pagination (fetch candles before this timestamp).
        Returns candles in reverse-chronological order (newest first).
        """
        if interval not in CANDLE_INTERVALS:
            raise ValueError(f"Unsupported interval '{interval}'. Toss API supports: {CANDLE_INTERVALS}")
        params: dict = {"symbol": symbol, "interval": interval, "count": min(count, 200)}
        if before:
            params["before"] = before
        data = await self._get("/api/v1/candles", params=params)
        candles = [Candle(**c) for c in data.get("candles", [])]
        return CandlePageResponse(candles=candles, nextBefore=data.get("nextBefore"))

    async def get_candles_all(
        self,
        symbol: str,
        interval: str = "1d",
        max_count: int = 500,
    ) -> list[Candle]:
        """
        Paginate through /api/v1/candles to fetch up to max_count candles.
        Uses the nextBefore cursor for pagination.
        """
        all_candles: list[Candle] = []
        before: Optional[str] = None
        while len(all_candles) < max_count:
            remaining = max_count - len(all_candles)
            page = await self.get_candles(symbol, interval, min(remaining, 200), before)
            all_candles.extend(page.candles)
            if not page.nextBefore or len(page.candles) == 0:
                break
            before = page.nextBefore
        return all_candles

    async def get_orderbook(self, symbol: str) -> OrderBookResponse:
        """GET /api/v1/orderbook — bid/ask depth."""
        data = await self._get("/api/v1/orderbook", params={"symbol": symbol})
        return OrderBookResponse(**data)

    async def get_price_limits(self, symbol: str) -> PriceLimitResponse:
        """GET /api/v1/price-limits — daily upper/lower price limits."""
        data = await self._get("/api/v1/price-limits", params={"symbol": symbol})
        return PriceLimitResponse(**data)

    # ------------------------------------------------------------------
    # Stock Information
    # ------------------------------------------------------------------

    async def get_stock_info(self, symbols: list[str]) -> list[StockInfo]:
        """
        GET /api/v1/stocks
        Basic stock information (name, market, currency, status) for up to 200 symbols.
        """
        if not symbols:
            return []
        results: list[StockInfo] = []
        for i in range(0, len(symbols), 200):
            batch = symbols[i:i + 200]
            data = await self._get("/api/v1/stocks", params={"symbols": ",".join(batch)})
            for item in data:
                try:
                    results.append(StockInfo(**item))
                except Exception as e:
                    log.warning("Failed to parse stock info", item=item, error=str(e))
        return results

    async def get_all_stocks(
        self,
        market: str,
        status: str = "ACTIVE",
        security_type: Optional[str] = None,
    ) -> list[ListedStock]:
        """
        GET /api/v1/stocks/all
        Full list of listed stocks by market.
        market: KOSPI | KOSDAQ | NYSE | NASDAQ | AMEX | KR_ETC | US_ETC
        """
        params: dict = {"market": market, "status": status}
        if security_type:
            params["securityType"] = security_type
        data = await self._get("/api/v1/stocks/all", params=params)
        return [ListedStock(**item) for item in data]

    # ------------------------------------------------------------------
    # Market Information
    # ------------------------------------------------------------------

    async def get_exchange_rate(
        self,
        base_currency: str = "USD",
        quote_currency: str = "KRW",
    ) -> ExchangeRateResponse:
        """
        GET /api/v1/exchange-rate
        KRW ↔ USD reference rate (refreshed every minute).
        """
        data = await self._get(
            "/api/v1/exchange-rate",
            params={"baseCurrency": base_currency, "quoteCurrency": quote_currency},
        )
        return ExchangeRateResponse(**data)

    async def get_kr_market_calendar(self, date: Optional[str] = None) -> KrMarketCalendarResponse:
        """
        GET /api/v1/market-calendar/KR
        Korean market operating schedule.
        date: YYYY-MM-DD (defaults to today).
        """
        params = {}
        if date:
            params["date"] = date
        data = await self._get("/api/v1/market-calendar/KR", params=params)
        return KrMarketCalendarResponse(**data)

    # ------------------------------------------------------------------
    # Account (read-only — no order execution in paper mode)
    # ------------------------------------------------------------------

    async def get_accounts(self) -> list[AccountInfo]:
        """GET /api/v1/accounts — list of user accounts."""
        data = await self._get("/api/v1/accounts")
        accounts = data if isinstance(data, list) else data.get("accounts", [])
        return [AccountInfo(**a) for a in accounts]

    async def get_account_assets(self, account_seq: str) -> list[AssetHolding]:
        """
        GET /api/v1/accounts/{accountSeq}/assets
        Holdings for a specific account (KR + US stocks).
        Only used to sync real account state for display — never to drive paper orders.
        """
        data = await self._get(f"/api/v1/accounts/{account_seq}/assets", account_seq=account_seq)
        assets = data if isinstance(data, list) else data.get("assets", [])
        return [AssetHolding(**a) for a in assets]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            log.info("Toss API client closed")


toss_client = TossClient()
