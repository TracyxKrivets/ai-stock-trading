"""OpenAI provider — uses gpt-4o-mini via the REST API (no SDK dependency)."""
from __future__ import annotations

import structlog
import httpx

from app.ai.providers.base import BaseAIProvider, SYSTEM_PROMPT
from app.config import settings

log = structlog.get_logger()

_API_URL = "https://api.openai.com/v1/chat/completions"
_TIMEOUT = 30.0


class OpenAIProvider(BaseAIProvider):
    name = "openai"
    model = "gpt-4o-mini"

    @property
    def is_available(self) -> bool:
        return bool(settings.openai_api_key)

    async def _call(self, prompt: str, max_tokens: int = 600) -> tuple[str, int, int]:
        if not self.is_available:
            return "OpenAI API key not configured.", 0, 0
        try:
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(
                    _API_URL,
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": max_tokens,
                        "temperature": 0.3,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["choices"][0]["message"]["content"].strip()
                usage = data.get("usage", {})
                return text, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        except httpx.HTTPStatusError as exc:
            log.warning("OpenAI API error", status=exc.response.status_code)
            return f"OpenAI API error {exc.response.status_code}: {exc.response.text[:200]}", 0, 0
        except Exception as exc:
            log.warning("OpenAI call failed", error=str(exc))
            return f"OpenAI request failed: {exc}", 0, 0
