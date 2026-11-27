from fastapi import APIRouter
from app.api import (
    health, markets, assets, prices,
    portfolio, positions, trades,
    strategies, performance, risk,
    paper, backtests, ai_research,
)

api_router = APIRouter()

api_router.include_router(health.router)
api_router.include_router(markets.router)
api_router.include_router(assets.router)
api_router.include_router(prices.router)
api_router.include_router(portfolio.router)
api_router.include_router(positions.router)
api_router.include_router(trades.router)
api_router.include_router(strategies.router)
api_router.include_router(performance.router)
api_router.include_router(risk.router)
api_router.include_router(paper.router)
api_router.include_router(backtests.router)
api_router.include_router(ai_research.router)
