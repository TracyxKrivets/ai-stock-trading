"""Base class and shared types for all trading strategies."""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional


@dataclass
class Signal:
    action: str                        # buy | sell | hold
    symbol: str
    market: str                        # KR | US
    quantity: Decimal                  # suggested shares — risk manager may reduce this
    price: Optional[Decimal]           # None = market order
    reason: str                        # human-readable explanation
    confidence: float                  # 0.0–1.0
    stop_loss: Optional[Decimal] = None
    take_profit: Optional[Decimal] = None
    strategy_name: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_actionable(self) -> bool:
        return self.action in ("buy", "sell") and self.quantity > 0 and self.confidence > 0


@dataclass
class StrategyParameters:
    """Override in each strategy subclass with typed fields."""
    pass


class InsufficientDataError(Exception):
    """Raised when not enough candles are available for a signal."""
    pass


class BaseStrategy(ABC):
    name: str
    strategy_type: str  # day | swing | longterm

    def __init__(self, parameters: StrategyParameters):
        self.parameters = parameters
        self.is_enabled = False

    @abstractmethod
    async def analyze(self, symbol: str, market: str, candles: list[dict]) -> Signal:
        """
        Analyze OHLCV candle data and return a trading signal.
        candles: list of dicts with keys: timestamp, open, high, low, close, volume
        """

    @abstractmethod
    def validate_parameters(self) -> bool:
        """Return True if all parameters are within acceptable ranges."""

    def hold(self, symbol: str, market: str, reason: str) -> Signal:
        """Convenience: return a HOLD signal."""
        return Signal(
            action="hold",
            symbol=symbol,
            market=market,
            quantity=Decimal("0"),
            price=None,
            reason=reason,
            confidence=0.0,
            strategy_name=self.name,
        )
