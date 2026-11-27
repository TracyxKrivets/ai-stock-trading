"""
Day Trading Strategy
Indicators: EMA, RSI, MACD, VWAP, Volume, ATR, Short-term momentum
Timeframe:  1-minute candles
Capital:    20% of paper portfolio
"""
from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
import structlog

from app.strategies.base import BaseStrategy, StrategyParameters, Signal, InsufficientDataError
from app.strategies.indicators import (
    candles_to_df, latest, ema, rsi, macd, vwap,
    atr, volume_ma, min_candles_needed,
)

log = structlog.get_logger()


@dataclass
class DayTradingParameters(StrategyParameters):
    # EMA windows
    ema_fast: int = 9
    ema_slow: int = 21
    # RSI
    rsi_period: int = 14
    rsi_overbought: float = 70.0
    rsi_oversold: float = 30.0
    rsi_entry_min: float = 50.0   # RSI must be above this to enter long
    # MACD
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    # VWAP
    vwap_window: int = 14
    # ATR (stop loss sizing)
    atr_period: int = 14
    atr_stop_multiplier: float = 2.0  # stop loss = entry - 2 * ATR
    atr_tp_multiplier: float = 3.0   # take profit = entry + 3 * ATR (1.5:1 R/R)
    # Volume
    volume_ma_period: int = 20
    min_volume_ratio: float = 1.2    # volume must be 1.2x the MA to confirm
    # Position sizing
    risk_per_trade_pct: Decimal = Decimal("0.005")


class DayTradingStrategy(BaseStrategy):
    """
    Entry rules (all must be true):
      1. EMA fast > EMA slow (bullish alignment)
      2. RSI > rsi_entry_min AND < rsi_overbought (momentum without overextension)
      3. MACD line > MACD signal (bullish momentum)
      4. Close > VWAP (trading above average price)
      5. Volume > Volume MA * min_volume_ratio (institutional participation)

    Exit rules (any triggers a sell):
      1. RSI > rsi_overbought (overbought)
      2. MACD line < MACD signal (momentum reversal)
      3. Close < VWAP (price fell below average)
      4. EMA fast < EMA slow (bearish crossover)

    Stop loss:  entry_price - (ATR * atr_stop_multiplier)
    Take profit: entry_price + (ATR * atr_tp_multiplier)
    Position size: risk_amount / (entry - stop_loss)
    """

    name = "Day Trading (EMA/RSI/MACD/VWAP/ATR)"
    strategy_type = "day"
    MIN_CANDLES = 50  # need at least 50 1-minute candles

    def __init__(self, parameters: Optional[DayTradingParameters] = None):
        super().__init__(parameters or DayTradingParameters())

    def validate_parameters(self) -> bool:
        p: DayTradingParameters = self.parameters  # type: ignore[assignment]
        return (
            0 < p.ema_fast < p.ema_slow
            and 0 < p.rsi_oversold < p.rsi_entry_min < p.rsi_overbought < 100
            and p.atr_stop_multiplier > 0
            and p.atr_tp_multiplier > p.atr_stop_multiplier
            and p.min_volume_ratio >= 1.0
        )

    async def analyze(self, symbol: str, market: str, candles: list[dict]) -> Signal:
        p: DayTradingParameters = self.parameters  # type: ignore[assignment]

        if len(candles) < self.MIN_CANDLES:
            raise InsufficientDataError(
                f"{self.name}: need {self.MIN_CANDLES} candles, got {len(candles)}"
            )

        df = candles_to_df(candles)

        # --- Compute indicators ---
        ema_fast_s = ema(df, p.ema_fast)
        ema_slow_s = ema(df, p.ema_slow)
        rsi_s = rsi(df, p.rsi_period)
        macd_r = macd(df, p.macd_fast, p.macd_slow, p.macd_signal)
        vwap_s = vwap(df, p.vwap_window)
        atr_s = atr(df, p.atr_period)
        vol_ma_s = volume_ma(df, p.volume_ma_period)

        # --- Extract latest values ---
        ef = latest(ema_fast_s)
        es = latest(ema_slow_s)
        rsi_v = latest(rsi_s)
        macd_line = latest(macd_r.line)
        macd_sig = latest(macd_r.signal)
        vwap_v = latest(vwap_s)
        atr_v = latest(atr_s)
        vol = float(df["volume"].iloc[-1])
        vol_ma_v = latest(vol_ma_s)
        close = float(df["close"].iloc[-1])

        # Guard against None (insufficient lookback for some indicators)
        if any(v is None for v in [ef, es, rsi_v, macd_line, macd_sig, vwap_v, atr_v, vol_ma_v]):
            return self.hold(symbol, market, "Indicators not ready — not enough history")

        # --- Check EXIT conditions (take priority) ---
        exit_reasons = []
        if rsi_v > p.rsi_overbought:
            exit_reasons.append(f"RSI overbought ({rsi_v:.1f})")
        if macd_line < macd_sig:
            exit_reasons.append("MACD bearish crossover")
        if close < vwap_v:
            exit_reasons.append(f"Price below VWAP ({close:.2f} < {vwap_v:.2f})")
        if ef < es:
            exit_reasons.append(f"EMA bearish ({ef:.2f} < {es:.2f})")

        if exit_reasons:
            reason = " | ".join(exit_reasons)
            # Confidence scales with how many exit conditions triggered
            confidence = min(len(exit_reasons) / 4.0, 1.0)
            stop_price = Decimal(str(round(close - atr_v * p.atr_stop_multiplier, 2)))
            return Signal(
                action="sell",
                symbol=symbol,
                market=market,
                quantity=Decimal("0"),  # risk manager will determine actual sell qty
                price=None,             # market order
                reason=f"EXIT: {reason}",
                confidence=confidence,
                stop_loss=stop_price,
                strategy_name=self.name,
                metadata={
                    "rsi": round(rsi_v, 2),
                    "macd_line": round(macd_line, 4),
                    "macd_signal": round(macd_sig, 4),
                    "close": round(close, 2),
                    "vwap": round(vwap_v, 2),
                    "ema_fast": round(ef, 2),
                    "ema_slow": round(es, 2),
                },
            )

        # --- Check ENTRY conditions ---
        entry_conditions = {
            "ema_bullish": ef > es,
            "rsi_range": p.rsi_entry_min < rsi_v < p.rsi_overbought,
            "macd_bullish": macd_line > macd_sig,
            "above_vwap": close > vwap_v,
            "volume_confirm": vol > vol_ma_v * p.min_volume_ratio,
        }
        met = sum(entry_conditions.values())
        all_met = all(entry_conditions.values())

        if not all_met:
            failed = [k for k, v in entry_conditions.items() if not v]
            return self.hold(symbol, market, f"Entry conditions not met: {failed}")

        # --- Calculate stop loss and take profit ---
        stop_loss = Decimal(str(round(close - atr_v * p.atr_stop_multiplier, 2)))
        take_profit = Decimal(str(round(close + atr_v * p.atr_tp_multiplier, 2)))
        risk_per_share = Decimal(str(close)) - stop_loss

        # Position sizing: risk_amount / risk_per_share
        # risk_amount will be calculated by risk manager, but we provide a nominal 1-unit signal
        # The risk manager uses stop_loss to compute final quantity.
        confidence = min(met / len(entry_conditions), 1.0)

        log.info(
            "Day trading BUY signal",
            symbol=symbol,
            close=close,
            rsi=round(rsi_v, 1),
            confidence=confidence,
        )

        return Signal(
            action="buy",
            symbol=symbol,
            market=market,
            quantity=Decimal("1"),   # placeholder — risk manager sizes position
            price=None,              # market order
            reason=(
                f"EMA{p.ema_fast}>{p.ema_slow} | RSI={rsi_v:.1f} | "
                f"MACD bullish | Above VWAP | Vol={vol/vol_ma_v:.1f}x"
            ),
            confidence=confidence,
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy_name=self.name,
            metadata={
                "rsi": round(rsi_v, 2),
                "macd_line": round(macd_line, 4),
                "macd_signal": round(macd_sig, 4),
                "close": round(close, 2),
                "vwap": round(vwap_v, 2),
                "ema_fast": round(ef, 2),
                "ema_slow": round(es, 2),
                "atr": round(atr_v, 4),
                "volume_ratio": round(vol / vol_ma_v, 2),
            },
        )
