"""Performance metric calculations for backtest results."""
from __future__ import annotations
import math
from typing import Sequence


def max_drawdown_pct(equity_curve: Sequence[float]) -> float:
    """Return maximum peak-to-trough drawdown as a percentage (0–100)."""
    if len(equity_curve) < 2:
        return 0.0
    peak = equity_curve[0]
    max_dd = 0.0
    for v in equity_curve:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (peak - v) / peak
            if dd > max_dd:
                max_dd = dd
    return max_dd * 100.0


def _period_returns(equity_curve: Sequence[float]) -> list[float]:
    return [
        (equity_curve[i] - equity_curve[i - 1]) / equity_curve[i - 1]
        for i in range(1, len(equity_curve))
        if equity_curve[i - 1] != 0
    ]


def sharpe_ratio(equity_curve: Sequence[float], periods_per_year: int = 252) -> float:
    """
    Annualized Sharpe ratio (risk-free rate = 0).
    Uses bar-over-bar percentage returns from the equity curve.
    """
    rets = _period_returns(equity_curve)
    if len(rets) < 2:
        return 0.0
    n = len(rets)
    mean_r = sum(rets) / n
    variance = sum((r - mean_r) ** 2 for r in rets) / (n - 1)
    std_r = math.sqrt(variance)
    if std_r == 0:
        return 0.0
    return (mean_r / std_r) * math.sqrt(periods_per_year)


def sortino_ratio(equity_curve: Sequence[float], periods_per_year: int = 252) -> float:
    """
    Annualized Sortino ratio (risk-free rate = 0, penalises only downside volatility).
    """
    rets = _period_returns(equity_curve)
    if len(rets) < 2:
        return 0.0
    n = len(rets)
    mean_r = sum(rets) / n
    downside = [r for r in rets if r < 0]
    if len(downside) < 2:
        return 0.0
    nd = len(downside)
    down_variance = sum(r ** 2 for r in downside) / nd
    down_std = math.sqrt(down_variance)
    if down_std == 0:
        return 0.0
    return (mean_r / down_std) * math.sqrt(periods_per_year)
