"""
Reusable technical indicator calculations.
All functions take a pandas DataFrame with columns: open, high, low, close, volume.
All return pandas Series or plain floats/named results.
Uses the `ta` library which wraps common indicator formulas.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import pandas as pd
import ta


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------

def candles_to_df(candles: list[dict]) -> pd.DataFrame:
    """Convert list of OHLCV dicts to a DataFrame indexed by timestamp."""
    df = pd.DataFrame(candles)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    df = df.set_index("timestamp").sort_index()
    # Ensure numeric types
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna()


def latest(series: pd.Series) -> Optional[float]:
    """Return the most recent non-NaN value, or None."""
    valid = series.dropna()
    return float(valid.iloc[-1]) if not valid.empty else None


# ---------------------------------------------------------------------------
# Trend indicators
# ---------------------------------------------------------------------------

def ema(df: pd.DataFrame, window: int) -> pd.Series:
    return ta.trend.EMAIndicator(close=df["close"], window=window).ema_indicator()


def sma(df: pd.DataFrame, window: int) -> pd.Series:
    return df["close"].rolling(window=window).mean()


def adx(df: pd.DataFrame, window: int = 14) -> pd.Series:
    """Average Directional Index — trend strength (>25 = trending)."""
    return ta.trend.ADXIndicator(
        high=df["high"], low=df["low"], close=df["close"], window=window
    ).adx()


# ---------------------------------------------------------------------------
# Momentum indicators
# ---------------------------------------------------------------------------

def rsi(df: pd.DataFrame, window: int = 14) -> pd.Series:
    return ta.momentum.RSIIndicator(close=df["close"], window=window).rsi()


@dataclass
class MACDResult:
    line: pd.Series
    signal: pd.Series
    histogram: pd.Series


def macd(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> MACDResult:
    m = ta.trend.MACD(
        close=df["close"], window_fast=fast, window_slow=slow, window_sign=signal
    )
    return MACDResult(line=m.macd(), signal=m.macd_signal(), histogram=m.macd_diff())


def stochastic_rsi(df: pd.DataFrame, window: int = 14) -> pd.Series:
    return ta.momentum.StochRSIIndicator(close=df["close"], window=window).stochrsi()


# ---------------------------------------------------------------------------
# Volatility indicators
# ---------------------------------------------------------------------------

def atr(df: pd.DataFrame, window: int = 14) -> pd.Series:
    return ta.volatility.AverageTrueRange(
        high=df["high"], low=df["low"], close=df["close"], window=window
    ).average_true_range()


def bollinger_bands(df: pd.DataFrame, window: int = 20, std: float = 2.0):
    bb = ta.volatility.BollingerBands(close=df["close"], window=window, window_dev=std)
    return bb.bollinger_hband(), bb.bollinger_mavg(), bb.bollinger_lband()


# ---------------------------------------------------------------------------
# Volume indicators
# ---------------------------------------------------------------------------

def vwap(df: pd.DataFrame, window: int = 14) -> pd.Series:
    """
    Rolling VWAP using the ta library.
    For true intraday VWAP (resets each session), intraday 1m data grouped by date is needed.
    This window-based version works well for strategy signal generation.
    """
    return ta.volume.VolumeWeightedAveragePrice(
        high=df["high"], low=df["low"], close=df["close"],
        volume=df["volume"], window=window
    ).volume_weighted_average_price()


def volume_ma(df: pd.DataFrame, window: int = 20) -> pd.Series:
    return df["volume"].rolling(window=window).mean()


def obv(df: pd.DataFrame) -> pd.Series:
    """On-Balance Volume."""
    return ta.volume.OnBalanceVolumeIndicator(
        close=df["close"], volume=df["volume"]
    ).on_balance_volume()


# ---------------------------------------------------------------------------
# Support & Resistance
# ---------------------------------------------------------------------------

def support_resistance(df: pd.DataFrame, lookback: int = 20) -> tuple[float, float]:
    """
    Simple support (recent low) and resistance (recent high) over `lookback` candles.
    Returns (support, resistance).
    """
    recent = df.tail(lookback)
    support = float(recent["low"].min())
    resistance = float(recent["high"].max())
    return support, resistance


# ---------------------------------------------------------------------------
# Minimum data requirements (candles needed before indicators are reliable)
# ---------------------------------------------------------------------------

def min_candles_needed(*windows: int, buffer: int = 10) -> int:
    """Return the minimum number of candles needed to compute all given windows."""
    return max(windows) + buffer
