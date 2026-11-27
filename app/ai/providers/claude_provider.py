"""Anthropic Claude provider — uses claude-haiku-4-5 via the Messages API."""
from __future__ import annotations

import structlog
import httpx

from app.ai.providers.base import BaseAIProvider, SYSTEM_PROMPT
from app.config import settings

log = structlog.get_logger()

_API_URL = "https://api.anthropic.com/v1/messages"
_TIMEOUT = 30.0
_ANTHROPIC_VERSION = "2023-06-01"


class ClaudeProvider(BaseAIProvider):
    name = "claude"
    model = "claude-haiku-4-5-20251001"

    @property
    def is_available(self) -> bool:
        return bool(settings.anthropic_api_key)

    async def _call(self, prompt: str, max_tokens: int = 600) -> tuple[str, int, int]:
        if not self.is_available:
            return "Anthropic API key not configured.", 0, 0
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(
                    _API_URL,
                    headers={
                        "x-api-key": settings.anthropic_api_key,
                        "anthropic-version": _ANTHROPIC_VERSION,
                        "content-type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "max_tokens": max_tokens,
                        "system": SYSTEM_PROMPT,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["content"][0]["text"].strip()
                usage = data.get("usage", {})
                return text, usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        except httpx.HTTPStatusError as exc:
            log.warning("Claude API error", status=exc.response.status_code)
            return f"Claude API error {exc.response.status_code}: {exc.response.text[:200]}", 0, 0
        except Exception as exc:
            log.warning("Claude call failed", error=str(exc))
            return f"Claude request failed: {exc}", 0, 0
