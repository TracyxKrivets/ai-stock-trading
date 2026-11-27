"""
Long-Term Investing Strategy
Technical layer: EMA 200 trend, relative momentum, volume accumulation
Fundamentals layer: Scoring system — scores can be loaded from DART (KR), SEC EDGAR (US),
                    or entered manually via POST /strategies/fundamentals/{symbol}
Timeframe: Daily candles (1d), rebalance every 90 days
Capital:   30% of paper portfolio, max 10% per position
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional
import structlog

from app.strategies.base import BaseStrategy, StrategyParameters, Signal, InsufficientDataError
from app.strategies.indicators import (
    candles_to_df, latest, ema, rsi, macd,
    atr, volume_ma, obv,
)

log = structlog.get_logger()


# ---------------------------------------------------------------------------
# Fundamentals scoring (populated externally — DART / SEC EDGAR / manual)
# ---------------------------------------------------------------------------

@dataclass
class FundamentalsScore:
    """
    0–100 composite score built from key financial metrics.
    Can be populated manually or via a future data provider integration.

    Data sources for future integration:
      Korean stocks: DART Open API (https://opendart.fss.or.kr)
      US stocks:     SEC EDGAR XBRL, Alpha Vantage Fundamentals, Financial Modeling Prep
    """
    symbol: str
    revenue_growth_score: float = 50.0  # 0-100: higher is better
    earnings_score: float = 50.0        # profitability, EPS growth
    valuation_score: float = 50.0       # P/E vs sector, P/B, EV/EBITDA
    cash_flow_score: float = 50.0       # FCF yield, FCF growth
    debt_score: float = 50.0            # D/E ratio, interest coverage
    moat_score: float = 50.0            # qualitative: brand, margins, market share

    @property
    def composite(self) -> float:
        weights = {
            "revenue_growth_score": 0.20,
            "earnings_score": 0.20,
            "valuation_score": 0.25,
            "cash_flow_score": 0.20,
            "debt_score": 0.10,
            "moat_score": 0.05,
        }
        return sum(
            getattr(self, attr) * w for attr, w in weights.items()
        )


# In-process fundamentals store (replace with DB in future milestone)
_fundamentals_store: dict[str, FundamentalsScore] = {}


def set_fundamentals(score: FundamentalsScore):
    """Register or update fundamentals data for a symbol."""
    _fundamentals_store[score.symbol.upper()] = score


def get_fundamentals(symbol: str) -> Optional[FundamentalsScore]:
    return _fundamentals_store.get(symbol.upper())


# ---------------------------------------------------------------------------
# Strategy parameters
# ---------------------------------------------------------------------------

@dataclass
class LongTermParameters(StrategyParameters):
    # Technical filters
    ema_long: int = 200
    ema_mid: int = 50
    rsi_period: int = 14
    rsi_max_entry: float = 65.0        # don't chase — enter below this
    volume_ma_period: int = 50         # longer MA for long-term volume trend
    min_volume_ratio: float = 0.8      # long-term entries tolerate lower volume days
    # RSI exit threshold (separate from entry — exits use a higher threshold)
    rsi_overbought_exit: float = 75.0
    # ATR for stop loss
    atr_period: int = 20
    atr_stop_multiplier: float = 3.0   # wider stop for long-term positions
    # Fundamentals thresholds (0-100)
    min_fundamentals_score: float = 60.0  # require score >= 60 to invest
    require_fundamentals: bool = False    # if False, invest on technicals alone
    # Portfolio rules
    max_position_pct: Decimal = Decimal("0.10")   # max 10% of portfolio per stock
    rebalance_days: int = 90
    # Position sizing
    risk_per_trade_pct: Decimal = Decimal("0.005")


class LongTermStrategy(BaseStrategy):
    """
    Entry rules:
      Technical (all required):
        1. Close > EMA 200 (long-term uptrend)
        2. EMA 50 trending upward (close > EMA 50 10 days ago)
        3. RSI < rsi_max_entry (not overextended)
        4. OBV trending up (accumulation)
        5. Volume MA healthy (not fading)

      Fundamentals (optional — requires FundamentalsScore to be loaded):
        6. Fundamentals composite score >= min_fundamentals_score

    Exit rules:
      1. Close < EMA 200 (broken long-term trend)
      2. RSI > 75 (severely overbought for a long-term hold)
      3. Volume collapsing (< 50% of MA for 5+ days)
      4. Fundamentals score drops below min_fundamentals_score (if data available)

    Stop loss:  entry - ATR * atr_stop_multiplier (wide stop for long-term)
    Take profit: None — long-term positions are exited on trend break, not fixed target
    """

    name = "Long-Term Investing (Trend + Fundamentals)"
    strategy_type = "longterm"
    MIN_CANDLES = 250  # 1 year of daily data

    def __init__(self, parameters: Optional[LongTermParameters] = None):
        super().__init__(parameters or LongTermParameters())

    def validate_parameters(self) -> bool:
        p: LongTermParameters = self.parameters  # type: ignore[assignment]
        return (
            0 < p.ema_mid < p.ema_long
            and 0 < p.rsi_max_entry < 100
            and p.atr_stop_multiplier > 0
            and 0 < float(p.max_position_pct) <= 1.0
        )

    async def analyze(self, symbol: str, market: str, candles: list[dict]) -> Signal:
        p: LongTermParameters = self.parameters  # type: ignore[assignment]

        if len(candles) < self.MIN_CANDLES:
            raise InsufficientDataError(
                f"{self.name}: need {self.MIN_CANDLES} daily candles, got {len(candles)}"
            )

        df = candles_to_df(candles)

        ema200 = latest(ema(df, p.ema_long))
        ema50 = latest(ema(df, p.ema_mid))
        rsi_v = latest(rsi(df, p.rsi_period))
        atr_v = latest(atr(df, p.atr_period))
        vol_ma_v = latest(volume_ma(df, p.volume_ma_period))
        obv_s = obv(df)

        close = float(df["close"].iloc[-1])
        vol = float(df["volume"].iloc[-1])

        if any(v is None for v in [ema200, ema50, rsi_v, atr_v, vol_ma_v]):
            return self.hold(symbol, market, "Indicators not ready")

        # EMA 50 trending: compare current EMA50 to EMA50 10 candles ago
        ema50_series = ema(df, p.ema_mid)
        ema50_10d_ago = float(ema50_series.iloc[-11]) if len(ema50_series) > 11 else ema50
        ema50_rising = ema50 > ema50_10d_ago

        # OBV trend: rising OBV = accumulation
        obv_rising = False
        if len(obv_s.dropna()) >= 20:
            obv_recent = obv_s.iloc[-10:].mean()
            obv_older = obv_s.iloc[-20:-10].mean()
            obv_rising = obv_recent > obv_older

        # --- Check EXIT conditions ---
        exit_reasons = []
        if close < ema200:
            exit_reasons.append(f"Price below EMA200 ({close:.2f} < {ema200:.2f})")
        if rsi_v > p.rsi_overbought_exit:
            exit_reasons.append(f"RSI severely overbought ({rsi_v:.1f})")

        # Volume collapse: last 5 days average < 50% of MA
        last5_vol = float(df["volume"].iloc[-5:].mean())
        if last5_vol < vol_ma_v * 0.5:
            exit_reasons.append(f"Volume collapsing ({last5_vol:.0f} < {vol_ma_v * 0.5:.0f})")

        # Check fundamentals exit
        fundamentals = get_fundamentals(symbol)
        if fundamentals and p.require_fundamentals:
            if fundamentals.composite < p.min_fundamentals_score:
                exit_reasons.append(
                    f"Fundamentals score too low ({fundamentals.composite:.1f} < {p.min_fundamentals_score})"
                )

        if exit_reasons:
            confidence = min(len(exit_reasons) / 3.0, 1.0)
            return Signal(
                action="sell",
                symbol=symbol,
                market=market,
                quantity=Decimal("0"),
                price=None,
                reason=f"LONGTERM EXIT: {' | '.join(exit_reasons)}",
                confidence=confidence,
                strategy_name=self.name,
                metadata={"rsi": round(rsi_v, 2), "ema200": round(ema200, 2)},
            )

        # --- Check ENTRY conditions ---
        entry_conditions = {
            "above_ema200": close > ema200,
            "ema50_rising": ema50_rising,
            "rsi_not_extended": rsi_v < p.rsi_max_entry,
            "obv_accumulating": obv_rising,
            "volume_healthy": vol >= vol_ma_v * p.min_volume_ratio,
        }

        # Fundamentals gate (optional)
        fundamentals_ok = True
        fundamentals_note = "No fundamentals data loaded"
        if fundamentals:
            fundamentals_ok = fundamentals.composite >= p.min_fundamentals_score
            fundamentals_note = f"Score={fundamentals.composite:.1f}"
            entry_conditions["fundamentals_pass"] = fundamentals_ok
        elif p.require_fundamentals:
            return self.hold(
                symbol, market,
                "Fundamentals required but not loaded. Use POST /strategies/fundamentals/{symbol}"
            )

        met = sum(entry_conditions.values())

        if not all(entry_conditions.values()):
            failed = [k for k, v in entry_conditions.items() if not v]
            return self.hold(symbol, market, f"Long-term entry not met: {failed}")

        stop_loss = Decimal(str(round(close - atr_v * p.atr_stop_multiplier, 2)))
        confidence = min(met / max(len(entry_conditions), 1), 1.0)

        log.info(
            "Long-term BUY signal",
            symbol=symbol,
            close=close,
            rsi=round(rsi_v, 1),
            fundamentals=fundamentals_note,
        )

        return Signal(
            action="buy",
            symbol=symbol,
            market=market,
            quantity=Decimal("1"),
            price=None,
            reason=(
                f"Above EMA200 | EMA50 rising | RSI={rsi_v:.1f} | "
                f"OBV accumulating | {fundamentals_note}"
            ),
            confidence=confidence,
            stop_loss=stop_loss,
            take_profit=None,  # Long-term: exit on trend break, not fixed target
            strategy_name=self.name,
            metadata={
                "rsi": round(rsi_v, 2),
                "ema200": round(ema200, 2),
                "ema50": round(ema50, 2),
                "atr": round(atr_v, 4),
                "fundamentals_score": fundamentals.composite if fundamentals else None,
                "obv_rising": obv_rising,
            },
        )
