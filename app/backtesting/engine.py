"""
Backtesting Engine
==================
Bar-by-bar historical simulation with strict no-look-ahead enforcement.

Execution model (end-of-bar fill):
  - At bar i, strategy analyzes candles[0 : i+1] (i+1 bars, bar i is the LAST visible candle).
  - Signal generated → fill at bar i's close.
  - Stop loss: if bar i's low <= stop_loss while in position, exit at stop_loss price.
  - Stop loss check runs BEFORE signal analysis on the same bar; if triggered, the bar's
    signal is skipped (conservative — avoids re-entry on the bar a stop fires).

Capital accounting:
  - `cash` = liquid capital (decreases on entry, increases on exit).
  - Equity curve = cash + unrealised P&L of open position (marked to bar close).
"""
from __future__ import annotations

import structlog
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from app.backtesting.metrics import max_drawdown_pct, sharpe_ratio, sortino_ratio
from app.config import settings
from app.risk.manager import calculate_position_size, RiskViolation
from app.strategies.base import BaseStrategy

log = structlog.get_logger()

# Fallback stop loss if the strategy does not provide one
_DEFAULT_STOP_PCT = Decimal("0.02")  # 2 % below entry


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------

@dataclass
class TradeRecord:
    entry_bar_idx: int
    entry_price: Decimal
    exit_bar_idx: int
    exit_price: Decimal
    quantity: Decimal
    stop_loss: Optional[Decimal]
    pnl: Decimal
    pnl_pct: float
    exit_reason: str   # "signal" | "stop_loss" | "end_of_data"


@dataclass
class BacktestResult:
    symbol: str
    market: str
    strategy_name: str
    initial_capital: Decimal
    final_capital: Decimal
    total_return_pct: float
    n_trades: int
    n_winning: int
    n_losing: int
    win_rate: float
    avg_win_pct: float
    avg_loss_pct: float
    profit_factor: float
    max_drawdown_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    trades: list[TradeRecord] = field(default_factory=list)
    equity_curve: list[float] = field(default_factory=list)


@dataclass
class _OpenPosition:
    entry_price: Decimal
    qty: Decimal
    stop_loss: Optional[Decimal]
    entry_bar: int
    entry_commission: Decimal


# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

class BacktestEngine:
    """Historical strategy simulation. Cannot be used for live order placement."""

    async def run(
        self,
        strategy: BaseStrategy,
        symbol: str,
        market: str,
        candles: list[dict],
        initial_capital: Decimal = Decimal("1000000"),
        commission_pct: Decimal = Decimal("0"),
        periods_per_year: int = 252,
    ) -> BacktestResult:
        """
        Run a full backtest on the supplied candles.

        Parameters
        ----------
        strategy:         Any BaseStrategy instance (DayTradingStrategy, etc.)
        candles:          OHLCV list in chronological order, oldest first.
                          Each dict must have: timestamp, open, high, low, close, volume.
        initial_capital:  Starting cash in KRW (or USD — same currency as prices).
        commission_pct:   Round-trip commission per leg as a fraction (e.g. 0.0005 = 0.05 %).
        periods_per_year: Used for Sharpe/Sortino annualisation (252 for daily, 97_020 for 1 m).
        """
        min_bars = strategy.MIN_CANDLES
        if len(candles) <= min_bars:
            raise ValueError(
                f"Backtest needs more than {min_bars} candles for {strategy.name}, "
                f"got {len(candles)}"
            )

        cash: Decimal = initial_capital
        position: Optional[_OpenPosition] = None
        trades: list[TradeRecord] = []
        equity_curve: list[float] = [float(initial_capital)]

        for i in range(min_bars - 1, len(candles)):
            bar = candles[i]
            bar_close = Decimal(str(bar["close"]))
            bar_low = Decimal(str(bar["low"]))
            stop_hit = False

            # ----------------------------------------------------------------
            # 1. Stop-loss check
            # ----------------------------------------------------------------
            if position is not None and position.stop_loss is not None:
                if bar_low <= position.stop_loss:
                    exit_p = position.stop_loss
                    exit_comm = exit_p * position.qty * commission_pct
                    proceeds = exit_p * position.qty - exit_comm
                    pnl = (
                        proceeds
                        - position.entry_price * position.qty
                        - position.entry_commission
                    )
                    pnl_pct = float(pnl / (position.entry_price * position.qty))
                    cash += proceeds
                    trades.append(TradeRecord(
                        entry_bar_idx=position.entry_bar,
                        entry_price=position.entry_price,
                        exit_bar_idx=i,
                        exit_price=exit_p,
                        quantity=position.qty,
                        stop_loss=position.stop_loss,
                        pnl=pnl,
                        pnl_pct=pnl_pct,
                        exit_reason="stop_loss",
                    ))
                    log.debug(
                        "Backtest stop-loss hit",
                        bar=i, symbol=symbol,
                        stop=float(exit_p), pnl=float(pnl),
                    )
                    position = None
                    stop_hit = True

            # ----------------------------------------------------------------
            # 2. Signal analysis (skip if stop fired this bar)
            # ----------------------------------------------------------------
            if not stop_hit:
                try:
                    signal = await strategy.analyze(symbol, market, candles[: i + 1])
                except Exception as exc:
                    log.debug("Strategy error during backtest", bar=i, error=str(exc))
                    signal = None

                if signal is not None:
                    if signal.action == "buy" and position is None:
                        entry_p = bar_close
                        sl = signal.stop_loss
                        if sl is None or sl >= entry_p:
                            sl = entry_p * (Decimal("1") - _DEFAULT_STOP_PCT)

                        try:
                            qty = calculate_position_size(
                                capital=initial_capital,  # size relative to initial for consistency
                                entry_price=entry_p,
                                stop_loss=sl,
                                risk_pct=settings.risk_per_trade_pct,
                            )
                        except RiskViolation:
                            qty = Decimal("0")

                        cost = entry_p * qty
                        entry_comm = cost * commission_pct
                        if qty > Decimal("0") and cost + entry_comm <= cash:
                            cash -= cost + entry_comm
                            position = _OpenPosition(
                                entry_price=entry_p,
                                qty=qty,
                                stop_loss=sl,
                                entry_bar=i,
                                entry_commission=entry_comm,
                            )
                            log.debug(
                                "Backtest entry",
                                bar=i, symbol=symbol,
                                price=float(entry_p), qty=float(qty),
                            )

                    elif signal.action == "sell" and position is not None:
                        exit_p = bar_close
                        exit_comm = exit_p * position.qty * commission_pct
                        proceeds = exit_p * position.qty - exit_comm
                        pnl = proceeds - position.entry_price * position.qty - position.entry_commission
                        pnl_pct = float(pnl / (position.entry_price * position.qty))
                        cash += proceeds
                        trades.append(TradeRecord(
                            entry_bar_idx=position.entry_bar,
                            entry_price=position.entry_price,
                            exit_bar_idx=i,
                            exit_price=exit_p,
                            quantity=position.qty,
                            stop_loss=position.stop_loss,
                            pnl=pnl,
                            pnl_pct=pnl_pct,
                            exit_reason="signal",
                        ))
                        log.debug(
                            "Backtest exit (signal)",
                            bar=i, symbol=symbol,
                            price=float(exit_p), pnl=float(pnl),
                        )
                        position = None

            # ----------------------------------------------------------------
            # 3. Mark equity to market
            # ----------------------------------------------------------------
            unrealised = Decimal("0")
            if position is not None:
                unrealised = (bar_close - position.entry_price) * position.qty
            equity_curve.append(float(cash + unrealised))

        # ----------------------------------------------------------------
        # 4. Force-close any remaining position at the last bar's close
        # ----------------------------------------------------------------
        if position is not None:
            last_bar = candles[-1]
            exit_p = Decimal(str(last_bar["close"]))
            exit_comm = exit_p * position.qty * commission_pct
            proceeds = exit_p * position.qty - exit_comm
            pnl = proceeds - position.entry_price * position.qty - position.entry_commission
            pnl_pct = float(pnl / (position.entry_price * position.qty))
            cash += proceeds
            trades.append(TradeRecord(
                entry_bar_idx=position.entry_bar,
                entry_price=position.entry_price,
                exit_bar_idx=len(candles) - 1,
                exit_price=exit_p,
                quantity=position.qty,
                stop_loss=position.stop_loss,
                pnl=pnl,
                pnl_pct=pnl_pct,
                exit_reason="end_of_data",
            ))
            equity_curve.append(float(cash))

        return _build_result(
            symbol=symbol,
            market=market,
            strategy_name=strategy.name,
            initial_capital=initial_capital,
            final_capital=cash,
            trades=trades,
            equity_curve=equity_curve,
            periods_per_year=periods_per_year,
        )


# ---------------------------------------------------------------------------
# Result builder
# ---------------------------------------------------------------------------

def _build_result(
    symbol: str,
    market: str,
    strategy_name: str,
    initial_capital: Decimal,
    final_capital: Decimal,
    trades: list[TradeRecord],
    equity_curve: list[float],
    periods_per_year: int,
) -> BacktestResult:
    n_trades = len(trades)
    winning = [t for t in trades if t.pnl > Decimal("0")]
    losing = [t for t in trades if t.pnl <= Decimal("0")]

    total_return_pct = (
        float((final_capital - initial_capital) / initial_capital * 100)
        if initial_capital > 0
        else 0.0
    )
    win_rate = len(winning) / n_trades if n_trades > 0 else 0.0
    avg_win_pct = (
        sum(t.pnl_pct for t in winning) / len(winning) * 100 if winning else 0.0
    )
    avg_loss_pct = (
        sum(t.pnl_pct for t in losing) / len(losing) * 100 if losing else 0.0
    )

    gross_profit = sum((t.pnl for t in winning), Decimal("0"))
    gross_loss = abs(sum((t.pnl for t in losing), Decimal("0")))
    pf = float(gross_profit / gross_loss) if gross_loss > Decimal("0") else float("inf")

    return BacktestResult(
        symbol=symbol,
        market=market,
        strategy_name=strategy_name,
        initial_capital=initial_capital,
        final_capital=final_capital,
        total_return_pct=total_return_pct,
        n_trades=n_trades,
        n_winning=len(winning),
        n_losing=len(losing),
        win_rate=win_rate,
        avg_win_pct=avg_win_pct,
        avg_loss_pct=avg_loss_pct,
        profit_factor=pf,
        max_drawdown_pct=max_drawdown_pct(equity_curve),
        sharpe_ratio=sharpe_ratio(equity_curve, periods_per_year),
        sortino_ratio=sortino_ratio(equity_curve, periods_per_year),
        trades=trades,
        equity_curve=equity_curve,
    )


# ---------------------------------------------------------------------------
# Global singleton
# ---------------------------------------------------------------------------

backtest_engine = BacktestEngine()
