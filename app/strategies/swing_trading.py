"""
Swing Trading Strategy
Indicators: EMA 20/50/200, RSI, MACD, Trend identification, Support/Resistance, Volume
Timeframe:  Daily candles (1d)
Capital:    30% of paper portfolio
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
import structlog

from app.strategies.base import BaseStrategy, StrategyParameters, Signal, InsufficientDataError
from app.strategies.indicators import (
    candles_to_df, latest, ema, rsi, macd,
    atr, volume_ma, adx, support_resistance,
)

log = structlog.get_logger()


@dataclass
class SwingTradingParameters(StrategyParameters):
    # EMA windows
    ema_short: int = 20
    ema_mid: int = 50
    ema_long: int = 200
    # RSI
    rsi_period: int = 14
    rsi_overbought: float = 70.0
    rsi_oversold: float = 30.0
    rsi_entry_max: float = 60.0   # enter below this to avoid chasing
    rsi_entry_min: float = 40.0   # enter above this — avoid oversold
    # MACD
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    # ADX (trend strength filter)
    adx_period: int = 14
    adx_min_trend: float = 20.0   # ADX > 20 = trending market
    # Support / resistance
    sr_lookback: int = 20
    sr_proximity_pct: float = 0.02  # within 2% of support = good entry
    # Volume
    volume_ma_period: int = 20
    min_volume_ratio: float = 1.0
    # ATR (stop loss)
    atr_period: int = 14
    atr_stop_multiplier: float = 1.5
    atr_tp_multiplier: float = 3.0
    # Position sizing
    risk_per_trade_pct: Decimal = Decimal("0.005")


class SwingTradingStrategy(BaseStrategy):
    """
    Entry rules (all must be true):
      1. Close > EMA 200 (long-term uptrend)
      2. EMA 20 > EMA 50 (medium-term bullish alignment)
      3. rsi_entry_min < RSI < rsi_entry_max (momentum building, not overextended)
      4. MACD line > MACD signal (or recent bullish crossover)
      5. ADX > adx_min_trend (confirmed trend — not ranging)
      6. Close within sr_proximity_pct of support level (buying near support)
      7. Volume >= Volume MA (participation)

    Exit rules (any triggers a sell):
      1. RSI > rsi_overbought (overbought)
      2. EMA 20 < EMA 50 (bearish alignment)
      3. Close < EMA 200 (broken long-term trend)
      4. MACD bearish crossover
      5. Close >= resistance * (1 - 0.005) (approaching resistance — take profit)

    Stop loss:  entry - ATR * atr_stop_multiplier
    Take profit: entry + ATR * atr_tp_multiplier
    """

    name = "Swing Trading (EMA 20/50/200 + Trend)"
    strategy_type = "swing"
    MIN_CANDLES = 220  # need enough for EMA 200

    def __init__(self, parameters: Optional[SwingTradingParameters] = None):
        super().__init__(parameters or SwingTradingParameters())

    def validate_parameters(self) -> bool:
        p: SwingTradingParameters = self.parameters  # type: ignore[assignment]
        return (
            0 < p.ema_short < p.ema_mid < p.ema_long
            and 0 < p.rsi_oversold < p.rsi_entry_min < p.rsi_entry_max < p.rsi_overbought < 100
            and p.atr_stop_multiplier > 0
            and p.atr_tp_multiplier > p.atr_stop_multiplier
        )

    async def analyze(self, symbol: str, market: str, candles: list[dict]) -> Signal:
        p: SwingTradingParameters = self.parameters  # type: ignore[assignment]

        if len(candles) < self.MIN_CANDLES:
            raise InsufficientDataError(
                f"{self.name}: need {self.MIN_CANDLES} daily candles, got {len(candles)}"
            )

        df = candles_to_df(candles)

        # --- Compute indicators ---
        ema20 = latest(ema(df, p.ema_short))
        ema50 = latest(ema(df, p.ema_mid))
        ema200 = latest(ema(df, p.ema_long))
        rsi_v = latest(rsi(df, p.rsi_period))
        macd_r = macd(df, p.macd_fast, p.macd_slow, p.macd_signal)
        macd_line = latest(macd_r.line)
        macd_sig = latest(macd_r.signal)
        atr_v = latest(atr(df, p.atr_period))
        adx_v = latest(adx(df, p.adx_period))
        vol_ma_v = latest(volume_ma(df, p.volume_ma_period))
        support, resistance = support_resistance(df, p.sr_lookback)

        close = float(df["close"].iloc[-1])
        vol = float(df["volume"].iloc[-1])

        if any(v is None for v in [ema20, ema50, ema200, rsi_v, macd_line, macd_sig, atr_v, adx_v, vol_ma_v]):
            return self.hold(symbol, market, "Indicators not ready — not enough history")

        # --- Check EXIT conditions ---
        exit_reasons = []
        if rsi_v > p.rsi_overbought:
            exit_reasons.append(f"RSI overbought ({rsi_v:.1f})")
        if ema20 < ema50:
            exit_reasons.append(f"EMA20 < EMA50 ({ema20:.2f} < {ema50:.2f})")
        if close < ema200:
            exit_reasons.append(f"Price below EMA200 ({close:.2f} < {ema200:.2f})")
        if macd_line < macd_sig:
            exit_reasons.append("MACD bearish crossover")
        # Approaching resistance — take profit
        if close >= resistance * (1 - 0.005):
            exit_reasons.append(f"Near resistance ({close:.2f} ≥ {resistance:.2f})")

        if exit_reasons:
            confidence = min(len(exit_reasons) / 4.0, 1.0)
            return Signal(
                action="sell",
                symbol=symbol,
                market=market,
                quantity=Decimal("0"),
                price=None,
                reason=f"SWING EXIT: {' | '.join(exit_reasons)}",
                confidence=confidence,
                stop_loss=Decimal(str(round(close - atr_v * p.atr_stop_multiplier, 2))),
                strategy_name=self.name,
                metadata={
                    "rsi": round(rsi_v, 2),
                    "ema20": round(ema20, 2),
                    "ema50": round(ema50, 2),
                    "ema200": round(ema200, 2),
                    "support": round(support, 2),
                    "resistance": round(resistance, 2),
                },
            )

        # --- Check ENTRY conditions ---
        near_support = close <= support * (1 + p.sr_proximity_pct)

        entry_conditions = {
            "above_ema200": close > ema200,
            "ema20_gt_ema50": ema20 > ema50,
            "rsi_range": p.rsi_entry_min < rsi_v < p.rsi_entry_max,
            "macd_bullish": macd_line > macd_sig,
            "trending": adx_v > p.adx_min_trend,
            "near_support": near_support,
            "volume_ok": vol >= vol_ma_v * p.min_volume_ratio,
        }
        met = sum(entry_conditions.values())

        if not all(entry_conditions.values()):
            failed = [k for k, v in entry_conditions.items() if not v]
            return self.hold(symbol, market, f"Swing entry not met: {failed}")

        stop_loss = Decimal(str(round(close - atr_v * p.atr_stop_multiplier, 2)))
        take_profit = Decimal(str(round(close + atr_v * p.atr_tp_multiplier, 2)))
        confidence = min(met / len(entry_conditions), 1.0)

        log.info(
            "Swing trading BUY signal",
            symbol=symbol,
            close=close,
            rsi=round(rsi_v, 1),
            adx=round(adx_v, 1),
            support=round(support, 2),
        )

        return Signal(
            action="buy",
            symbol=symbol,
            market=market,
            quantity=Decimal("1"),
            price=None,
            reason=(
                f"Above EMA200 | EMA20>EMA50 | RSI={rsi_v:.1f} | "
                f"MACD bullish | ADX={adx_v:.1f} | Near support={support:.2f}"
            ),
            confidence=confidence,
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy_name=self.name,
            metadata={
                "rsi": round(rsi_v, 2),
                "macd_line": round(macd_line, 4),
                "ema20": round(ema20, 2),
                "ema50": round(ema50, 2),
                "ema200": round(ema200, 2),
                "adx": round(adx_v, 2),
                "support": round(support, 2),
                "resistance": round(resistance, 2),
                "atr": round(atr_v, 4),
                "volume_ratio": round(vol / vol_ma_v, 2),
            },
        )
