"""
Milestone 7 — AI Research Integration tests.
No real API calls are made.  A MockAIProvider is injected via monkeypatch.
"""
import pytest
from unittest.mock import patch, AsyncMock

from app.ai.providers.base import BaseAIProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.claude_provider import ClaudeProvider
from app.ai import registry as ai_registry


# ---------------------------------------------------------------------------
# Mock provider used in every test that needs a real response
# ---------------------------------------------------------------------------

class MockAIProvider(BaseAIProvider):
    name = "mock"
    model = "mock-model-1"

    @property
    def is_available(self) -> bool:
        return True

    async def _call(self, prompt: str, max_tokens: int = 600) -> tuple[str, int, int]:
        return f"Mock analysis for prompt length {len(prompt)}", 100, 50


_mock_provider = MockAIProvider()


# ---------------------------------------------------------------------------
# Provider availability
# ---------------------------------------------------------------------------

def test_openai_unavailable_without_key():
    with patch("app.ai.providers.openai_provider.settings") as s:
        s.openai_api_key = ""
        p = OpenAIProvider()
        assert p.is_available is False


def test_openai_available_with_key():
    with patch("app.ai.providers.openai_provider.settings") as s:
        s.openai_api_key = "sk-test-key"
        p = OpenAIProvider()
        assert p.is_available is True


def test_gemini_unavailable_without_key():
    with patch("app.ai.providers.gemini_provider.settings") as s:
        s.gemini_api_key = ""
        p = GeminiProvider()
        assert p.is_available is False


def test_gemini_available_with_key():
    with patch("app.ai.providers.gemini_provider.settings") as s:
        s.gemini_api_key = "AIza-test-key"
        p = GeminiProvider()
        assert p.is_available is True


def test_claude_unavailable_without_key():
    with patch("app.ai.providers.claude_provider.settings") as s:
        s.anthropic_api_key = ""
        p = ClaudeProvider()
        assert p.is_available is False


def test_claude_available_with_key():
    with patch("app.ai.providers.claude_provider.settings") as s:
        s.anthropic_api_key = "sk-ant-test-key"
        p = ClaudeProvider()
        assert p.is_available is True


# ---------------------------------------------------------------------------
# Provider graceful degradation (no key → returns message, not exception)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_openai_returns_message_without_key():
    with patch("app.ai.providers.openai_provider.settings") as s:
        s.openai_api_key = ""
        p = OpenAIProvider()
        text, pt, ct = await p._call("test prompt")
        assert "not configured" in text.lower()
        assert pt == 0 and ct == 0


@pytest.mark.asyncio
async def test_gemini_returns_message_without_key():
    with patch("app.ai.providers.gemini_provider.settings") as s:
        s.gemini_api_key = ""
        p = GeminiProvider()
        text, pt, ct = await p._call("test prompt")
        assert "not configured" in text.lower()


@pytest.mark.asyncio
async def test_claude_returns_message_without_key():
    with patch("app.ai.providers.claude_provider.settings") as s:
        s.anthropic_api_key = ""
        p = ClaudeProvider()
        text, pt, ct = await p._call("test prompt")
        assert "not configured" in text.lower()


# ---------------------------------------------------------------------------
# Base class prompt builders (using MockAIProvider)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_analyze_market_returns_text():
    text, pt, ct = await _mock_provider.analyze_market(
        symbol="AAPL",
        context={
            "current_price": 150.0,
            "daily_change_pct": 1.5,
            "volume": 50_000_000,
            "market": "US",
            "signals": [
                {"strategy": "swing", "action": "buy", "confidence": 0.8, "reason": "EMA crossover"},
            ],
        },
    )
    assert isinstance(text, str)
    assert len(text) > 0
    assert pt == 100 and ct == 50


@pytest.mark.asyncio
async def test_summarize_news_returns_text():
    text, pt, ct = await _mock_provider.summarize_news(
        symbol="AAPL",
        news_items=["Apple hits record revenue", "New iPhone launch boosts sales"],
    )
    assert isinstance(text, str)
    assert len(text) > 0


@pytest.mark.asyncio
async def test_summarize_news_empty_list():
    text, pt, ct = await _mock_provider.summarize_news(symbol="AAPL", news_items=[])
    assert "No news" in text
    assert pt == 0 and ct == 0


@pytest.mark.asyncio
async def test_evaluate_strategy_returns_text():
    text, pt, ct = await _mock_provider.evaluate_strategy(
        strategy_type="swing",
        performance_data={
            "total_return_pct": 12.5,
            "win_rate": 0.58,
            "profit_factor": 1.7,
            "max_drawdown_pct": 7.2,
            "sharpe_ratio": 1.1,
            "n_trades": 32,
        },
    )
    assert isinstance(text, str)
    assert len(text) > 0


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def test_registry_returns_none_when_no_provider_available():
    with patch.object(ai_registry, "_ALL_PROVIDERS", []):
        result = ai_registry.get_provider()
        assert result is None


def test_registry_returns_available_provider():
    with patch.object(ai_registry, "_ALL_PROVIDERS", [_mock_provider]):
        with patch.object(ai_registry, "_BY_NAME", {"mock": _mock_provider}):
            result = ai_registry.get_provider()
            assert result is _mock_provider


def test_registry_returns_named_provider():
    with patch.object(ai_registry, "_BY_NAME", {"mock": _mock_provider}):
        result = ai_registry.get_provider("mock")
        assert result is _mock_provider


def test_registry_returns_none_for_unknown_name():
    result = ai_registry.get_provider("nonexistent_provider_xyz")
    assert result is None


def test_list_providers_returns_all_three():
    providers = ai_registry.list_providers()
    names = {p["name"] for p in providers}
    assert names == {"openai", "gemini", "claude"}
    for p in providers:
        assert "is_available" in p
        assert "model" in p


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_providers_endpoint(client):
    response = await client.get("/ai/providers")
    assert response.status_code == 200
    data = response.json()
    assert "providers" in data
    assert len(data["providers"]) == 3


@pytest.mark.asyncio
async def test_analyze_no_provider_returns_message(client):
    """With no API keys set, the endpoint returns a message rather than an error."""
    with patch("app.api.ai_research.get_provider", return_value=None):
        response = await client.post("/ai/analyze", json={
            "symbol": "AAPL",
            "market": "US",
            "context": {"current_price": 150.0},
        })
    assert response.status_code == 200
    data = response.json()
    assert data["provider"] is None
    assert "not configured" in data["result"].lower() or "No AI" in data["result"]


@pytest.mark.asyncio
async def test_analyze_with_mock_provider(client):
    with patch("app.api.ai_research.get_provider", return_value=_mock_provider):
        response = await client.post("/ai/analyze", json={
            "symbol": "AAPL",
            "market": "US",
            "context": {
                "current_price": 150.0,
                "daily_change_pct": 1.5,
                "volume": 50_000_000,
                "signals": [],
            },
        })
    assert response.status_code == 200
    data = response.json()
    assert data["provider"] == "mock"
    assert data["symbol"] == "AAPL"
    assert "result" in data
    assert data["research_id"] is not None
    assert data["prompt_tokens"] == 100
    assert data["completion_tokens"] == 50


@pytest.mark.asyncio
async def test_summarize_news_with_mock_provider(client):
    with patch("app.api.ai_research.get_provider", return_value=_mock_provider):
        response = await client.post("/ai/summarize-news", json={
            "symbol": "TSLA",
            "news_items": ["Tesla announces new Gigafactory", "EV sales hit record in Q3"],
        })
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "TSLA"
    assert data["news_count"] == 2
    assert "result" in data
    assert data["research_id"] is not None


@pytest.mark.asyncio
async def test_evaluate_strategy_with_mock_provider(client):
    with patch("app.api.ai_research.get_provider", return_value=_mock_provider):
        response = await client.post("/ai/evaluate-strategy", json={
            "strategy_type": "swing",
            "performance_data": {
                "total_return_pct": 12.5,
                "win_rate": 0.58,
                "profit_factor": 1.7,
                "max_drawdown_pct": 7.2,
                "sharpe_ratio": 1.1,
                "n_trades": 32,
            },
        })
    assert response.status_code == 200
    data = response.json()
    assert data["strategy_type"] == "swing"
    assert data["provider"] == "mock"
    assert data["research_id"] is not None


@pytest.mark.asyncio
async def test_list_research_endpoint(client):
    response = await client.get("/ai/research")
    assert response.status_code == 200
    data = response.json()
    assert "count" in data
    assert "records" in data


@pytest.mark.asyncio
async def test_get_research_by_id(client):
    # Create a record first
    with patch("app.api.ai_research.get_provider", return_value=_mock_provider):
        post_resp = await client.post("/ai/analyze", json={
            "symbol": "RESEARCH_TEST",
            "market": "US",
            "context": {},
        })
    assert post_resp.status_code == 200
    research_id = post_resp.json()["research_id"]

    get_resp = await client.get(f"/ai/research/{research_id}")
    assert get_resp.status_code == 200
    data = get_resp.json()
    assert data["id"] == research_id
    assert data["subject"] == "RESEARCH_TEST"
    assert data["result"] is not None


@pytest.mark.asyncio
async def test_get_research_not_found(client):
    response = await client.get("/ai/research/999999")
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# HTTP error handling in providers (mock httpx to simulate API failures)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_openai_handles_http_error_gracefully():
    import httpx
    with patch("app.ai.providers.openai_provider.settings") as s:
        s.openai_api_key = "sk-test"
        p = OpenAIProvider()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = httpx.HTTPStatusError(
                "401 Unauthorized",
                request=httpx.Request("POST", "https://api.openai.com"),
                response=httpx.Response(401, text="Unauthorized"),
            )
            text, pt, ct = await p._call("test")
            assert "error" in text.lower() or "401" in text
            assert pt == 0 and ct == 0


@pytest.mark.asyncio
async def test_gemini_handles_network_error_gracefully():
    import httpx
    with patch("app.ai.providers.gemini_provider.settings") as s:
        s.gemini_api_key = "AIza-test"
        p = GeminiProvider()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = httpx.ConnectError("Connection refused")
            text, pt, ct = await p._call("test")
            assert "failed" in text.lower() or "error" in text.lower()
            assert pt == 0 and ct == 0


@pytest.mark.asyncio
async def test_claude_handles_network_error_gracefully():
    import httpx
    with patch("app.ai.providers.claude_provider.settings") as s:
        s.anthropic_api_key = "sk-ant-test"
        p = ClaudeProvider()
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.side_effect = httpx.ConnectError("Connection refused")
            text, pt, ct = await p._call("test")
            assert "failed" in text.lower() or "error" in text.lower()
            assert pt == 0 and ct == 0
