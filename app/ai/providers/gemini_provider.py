"""Google Gemini provider — uses gemini-1.5-flash via the REST API."""
from __future__ import annotations

import structlog
import httpx

from app.ai.providers.base import BaseAIProvider, SYSTEM_PROMPT
from app.config import settings

log = structlog.get_logger()

_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent"
_TIMEOUT = 30.0


class GeminiProvider(BaseAIProvider):
    name = "gemini"
    model = "gemini-1.5-flash"

    @property
    def is_available(self) -> bool:
        return bool(settings.gemini_api_key)

    async def _call(self, prompt: str, max_tokens: int = 600) -> tuple[str, int, int]:
        if not self.is_available:
            return "Gemini API key not configured.", 0, 0
        try:
            full_prompt = f"{SYSTEM_PROMPT}\n\n{prompt}"
            async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                resp = await client.post(
                    _API_URL,
                    params={"key": settings.gemini_api_key},
                    json={
                        "contents": [{"parts": [{"text": full_prompt}]}],
                        "generationConfig": {
                            "maxOutputTokens": max_tokens,
                            "temperature": 0.3,
                        },
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data["candidates"][0]["content"]["parts"][0]["text"].strip()
                )
                meta = data.get("usageMetadata", {})
                prompt_tokens = meta.get("promptTokenCount", 0)
                completion_tokens = meta.get("candidatesTokenCount", 0)
                return text, prompt_tokens, completion_tokens
        except httpx.HTTPStatusError as exc:
            log.warning("Gemini API error", status=exc.response.status_code)
            return f"Gemini API error {exc.response.status_code}: {exc.response.text[:200]}", 0, 0
        except Exception as exc:
            log.warning("Gemini call failed", error=str(exc))
            return f"Gemini request failed: {exc}", 0, 0
