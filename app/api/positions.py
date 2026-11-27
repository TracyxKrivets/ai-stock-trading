from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.position import Position

router = APIRouter()


@router.get("/positions", tags=["Positions"])
async def get_positions(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Position))
    positions = result.scalars().all()
    return {
        "count": len(positions),
        "positions": [
            {
                "id": p.id,
                "symbol": p.symbol,
                "market": p.market,
                "quantity": float(p.quantity),
                "avg_entry_price": float(p.avg_entry_price),
                "current_price": float(p.current_price) if p.current_price else None,
                "unrealized_pnl": p.unrealized_pnl,
                "market_value": p.market_value,
                "strategy_type": p.strategy_type,
            }
            for p in positions
        ],
    }
