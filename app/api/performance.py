from fastapi import APIRouter

router = APIRouter()


@router.get("/performance", tags=["Performance"])
async def get_performance():
    """Strategy performance metrics. Full implementation in Milestone 5 (Backtesting)."""
    return {
        "message": "Performance metrics will be available after Milestone 5",
        "metrics": ["total_return", "win_rate", "profit_factor", "sharpe_ratio", "max_drawdown"],
    }
