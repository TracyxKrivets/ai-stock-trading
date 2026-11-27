"""
Base AI provider interface.

All providers share the same prompt builders so research is consistent
regardless of which model answers. Only the HTTP call (_call) differs.
"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod


SYSTEM_PROMPT = (
    "You are a professional financial research assistant for a paper-trading system. "
    "Provide concise, structured analysis. Never recommend placing real trades. "
    "Always highlight key risks. Respond in plain text with clear sections."
)


class BaseAIProvider(ABC):
    name: str    # e.g. "openai"
    model: str   # e.g. "gpt-4o-mini"

    # --- Abstract interface -------------------------------------------------

    @abstractmethod
    async def _call(self, prompt: str, max_tokens: int = 600) -> tuple[str, int, int]:
        """
        Make the provider API call.
        Returns (response_text, prompt_tokens, completion_tokens).
        Must handle HTTP errors gracefully (return error string, 0, 0).
        """

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider's API key is configured."""

    # --- Shared research methods (prompt-building lives here) ---------------

    async def analyze_market(self, symbol: str, context: dict) -> tuple[str, int, int]:
        """
        Analyze market data for a symbol.
        context keys: current_price, daily_change_pct, volume, market, signals (list)
        """
        signals_text = ""
        for sig in context.get("signals", []):
            signals_text += (
                f"  • {sig.get('strategy','?')} → {sig.get('action','?').upper()} "
                f"(confidence {sig.get('confidence',0):.0%}): {sig.get('reason','')}\n"
            )
        if not signals_text:
            signals_text = "  • No strategy signals available\n"

        prompt = (
            f"Analyze the following market data for {symbol} ({context.get('market','?')} market):\n\n"
            f"Current price: {context.get('current_price', 'N/A')}\n"
            f"Daily change:  {context.get('daily_change_pct', 'N/A')}%\n"
            f"Volume:        {context.get('volume', 'N/A')}\n\n"
            f"Strategy signals:\n{signals_text}\n"
            "Provide a 3-section analysis:\n"
            "1. MARKET SENTIMENT (2-3 sentences)\n"
            "2. KEY OBSERVATIONS (3 bullet points)\n"
            "3. RISK FACTORS (2-3 bullet points)\n"
            "Keep each section concise. This is for a paper-trading system."
        )
        return await self._call(prompt, max_tokens=600)

    async def summarize_news(self, symbol: str, news_items: list[str]) -> tuple[str, int, int]:
        """Summarize a list of news headlines / article excerpts for a symbol."""
        if not news_items:
            return "No news items provided.", 0, 0
        items_text = "\n".join(f"{i+1}. {item}" for i, item in enumerate(news_items[:10]))
        prompt = (
            f"Summarize the following financial news items about {symbol}.\n\n"
            f"{items_text}\n\n"
            "Provide:\n"
            "• OVERALL SENTIMENT: (bullish / bearish / neutral) in one sentence\n"
            "• KEY THEMES: 3–5 bullet points covering the main topics\n"
            "• POTENTIAL MARKET IMPACT: 1-2 sentences\n"
            "Be concise and factual."
        )
        return await self._call(prompt, max_tokens=500)

    async def evaluate_strategy(self, strategy_type: str, performance_data: dict) -> tuple[str, int, int]:
        """Evaluate backtest or live strategy performance and suggest improvements."""
        metrics = json.dumps(performance_data, indent=2)
        prompt = (
            f"Evaluate the following performance metrics for a {strategy_type} trading strategy:\n\n"
            f"{metrics}\n\n"
            "Provide:\n"
            "1. PERFORMANCE SUMMARY (2-3 sentences — is this good/bad for this strategy type?)\n"
            "2. STRENGTHS (2 bullet points)\n"
            "3. WEAKNESSES (2 bullet points)\n"
            "4. SUGGESTED IMPROVEMENTS (2 specific, actionable suggestions)\n"
            "Reference typical benchmarks (e.g. Sharpe > 1.0 is good, win rate > 50% for trend strategies)."
        )
        return await self._call(prompt, max_tokens=600)
