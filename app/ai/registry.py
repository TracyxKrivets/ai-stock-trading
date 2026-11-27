"""
AI Provider Registry
====================
Maintains the three optional providers and routes research requests
to whichever provider is configured and requested.

Availability is checked at call-time (API keys come from env, not init).
"""
from __future__ import annotations

from typing import Optional

import structlog

from app.ai.providers.base import BaseAIProvider
from app.ai.providers.claude_provider import ClaudeProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.config import settings

log = structlog.get_logger()

# Ordered list — first entry is the fall-through default
_ALL_PROVIDERS: list[BaseAIProvider] = [
    ClaudeProvider(),
    OpenAIProvider(),
    GeminiProvider(),
]

_BY_NAME: dict[str, BaseAIProvider] = {p.name: p for p in _ALL_PROVIDERS}


def get_provider(name: Optional[str] = None) -> Optional[BaseAIProvider]:
    """
    Return the requested provider (by name) if available, or the configured
    default, or the first available provider.  Returns None if nothing is set up.
    """
    # Explicit name requested
    if name:
        p = _BY_NAME.get(name.lower())
        if p and p.is_available:
            return p
        if p:
            log.warning("Requested AI provider not configured", provider=name)
        else:
            log.warning("Unknown AI provider requested", provider=name)
        return None

    # Use the configured default
    default = settings.ai_default_provider.lower()
    if default != "none" and default in _BY_NAME:
        p = _BY_NAME[default]
        if p.is_available:
            return p

    # Fall through to first available
    for p in _ALL_PROVIDERS:
        if p.is_available:
            return p

    return None


def list_providers() -> list[dict]:
    """Return all providers with their name, model, and availability."""
    return [
        {
            "name": p.name,
            "model": p.model,
            "is_available": p.is_available,
            "is_default": p.name == settings.ai_default_provider.lower(),
        }
        for p in _ALL_PROVIDERS
    ]
