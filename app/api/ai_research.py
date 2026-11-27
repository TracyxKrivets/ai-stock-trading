"""
AI Research API
===============
Optional AI-powered analysis. All endpoints degrade gracefully when no
provider is configured — they return a helpful message instead of an error.

IMPORTANT: AI outputs are advisory only. They cannot place orders or
override the risk manager under any circumstances.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.registry import get_provider, list_providers
from app.database import get_db
from app.models.ai_research import AIResearch

router = APIRouter()

_NO_PROVIDER_MSG = (
    "No AI provider is configured. Add at least one of: "
    "ANTHROPIC_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY to your .env file."
)


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class AnalyzeMarketRequest(BaseModel):
    symbol: str
    market: str = Field("KR", description="KR or US")
    context: dict = Field(
        default_factory=dict,
        description="Optional market context: current_price, daily_change_pct, volume, signals",
    )
    provider: Optional[str] = Field(None, description="openai | gemini | claude (default: auto)")


class SummarizeNewsRequest(BaseModel):
    symbol: str
    news_items: list[str] = Field(..., min_length=1, description="Headlines or article excerpts")
    provider: Optional[str] = None


class EvaluateStrategyRequest(BaseModel):
    strategy_type: str = Field(..., description="day | swing | longterm")
    performance_data: dict = Field(
        ...,
        description="Metrics dict: total_return_pct, win_rate, profit_factor, sharpe_ratio, etc.",
    )
    provider: Optional[str] = None


# ---------------------------------------------------------------------------
# DB persistence helper
# ---------------------------------------------------------------------------

async def _save_research(
    db: AsyncSession,
    provider_name: str,
    research_type: str,
    subject: str,
    result: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> AIResearch:
    record = AIResearch(
        provider=provider_name,
        research_type=research_type,
        subject=subject,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        result=result,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/ai/providers", tags=["AI Research"])
async def get_ai_providers():
    """List all supported AI providers and whether each is currently configured."""
    return {
        "providers": list_providers(),
        "note": _NO_PROVIDER_MSG,
    }


@router.post("/ai/analyze", tags=["AI Research"])
async def analyze_market(request: AnalyzeMarketRequest, db: AsyncSession = Depends(get_db)):
    """
    AI-powered market analysis for a symbol.

    Optionally include market context (price, volume, strategy signals) for richer output.
    If no provider is configured, returns a descriptive message rather than an error.
    """
    provider = get_provider(request.provider)
    if provider is None:
        return {
            "symbol": request.symbol,
            "provider": None,
            "result": _NO_PROVIDER_MSG,
            "research_id": None,
        }

    result, pt, ct = await provider.analyze_market(
        symbol=request.symbol.upper(),
        context={**request.context, "market": request.market.upper()},
    )
    record = await _save_research(
        db, provider.name, "market_analysis", request.symbol.upper(), result, pt, ct
    )
    return {
        "symbol": request.symbol.upper(),
        "market": request.market.upper(),
        "provider": provider.name,
        "model": provider.model,
        "result": result,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "research_id": record.id,
    }


@router.post("/ai/summarize-news", tags=["AI Research"])
async def summarize_news(request: SummarizeNewsRequest, db: AsyncSession = Depends(get_db)):
    """
    Summarize financial news items for a symbol.

    Pass up to 10 headlines or article excerpts. Returns overall sentiment,
    key themes, and potential market impact.
    """
    provider = get_provider(request.provider)
    if provider is None:
        return {
            "symbol": request.symbol,
            "provider": None,
            "result": _NO_PROVIDER_MSG,
            "research_id": None,
        }

    result, pt, ct = await provider.summarize_news(
        symbol=request.symbol.upper(),
        news_items=request.news_items,
    )
    record = await _save_research(
        db, provider.name, "news_summary", request.symbol.upper(), result, pt, ct
    )
    return {
        "symbol": request.symbol.upper(),
        "news_count": len(request.news_items),
        "provider": provider.name,
        "model": provider.model,
        "result": result,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "research_id": record.id,
    }


@router.post("/ai/evaluate-strategy", tags=["AI Research"])
async def evaluate_strategy(request: EvaluateStrategyRequest, db: AsyncSession = Depends(get_db)):
    """
    AI evaluation of strategy performance metrics.

    Accepts the same metrics returned by POST /backtests/run. Returns
    a performance summary, identified strengths/weaknesses, and actionable
    improvement suggestions.
    """
    provider = get_provider(request.provider)
    if provider is None:
        return {
            "strategy_type": request.strategy_type,
            "provider": None,
            "result": _NO_PROVIDER_MSG,
            "research_id": None,
        }

    result, pt, ct = await provider.evaluate_strategy(
        strategy_type=request.strategy_type,
        performance_data=request.performance_data,
    )
    record = await _save_research(
        db, provider.name, "strategy_evaluation", request.strategy_type, result, pt, ct
    )
    return {
        "strategy_type": request.strategy_type,
        "provider": provider.name,
        "model": provider.model,
        "result": result,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "research_id": record.id,
    }


@router.get("/ai/research", tags=["AI Research"])
async def list_research(db: AsyncSession = Depends(get_db)):
    """List the 20 most recent AI research records."""
    result = await db.execute(
        select(AIResearch).order_by(AIResearch.created_at.desc()).limit(20)
    )
    records = result.scalars().all()
    return {
        "count": len(records),
        "records": [
            {
                "id": r.id,
                "provider": r.provider,
                "research_type": r.research_type,
                "subject": r.subject,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "created_at": r.created_at.isoformat(),
                "result_preview": (r.result or "")[:200],
            }
            for r in records
        ],
    }


@router.get("/ai/research/{research_id}", tags=["AI Research"])
async def get_research(research_id: int, db: AsyncSession = Depends(get_db)):
    """Get a specific AI research record with the full result text."""
    result = await db.execute(
        select(AIResearch).where(AIResearch.id == research_id)
    )
    record = result.scalar_one_or_none()
    if record is None:
        raise HTTPException(status_code=404, detail=f"Research record {research_id} not found")
    return {
        "id": record.id,
        "provider": record.provider,
        "research_type": record.research_type,
        "subject": record.subject,
        "prompt_tokens": record.prompt_tokens,
        "completion_tokens": record.completion_tokens,
        "result": record.result,
        "created_at": record.created_at.isoformat(),
    }
