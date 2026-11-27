from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.trade import Trade

router = APIRouter()


@router.get("/trades", tags=["Trades"])
async def list_trades(
    limit: int = Query(50, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Trade).order_by(Trade.opened_at.desc()).limit(limit).offset(offset)
    result = await db.execute(stmt)
    trades = result.scalars().all()
    return {
        "count": len(trades),
        "trades": [
            {
                "id": t.id,
                "symbol": t.symbol,
                "market": t.market,
                "side": t.side,
                "quantity": float(t.quantity),
                "entry_price": float(t.entry_price),
                "exit_price": float(t.exit_price) if t.exit_price else None,
                "realized_pnl": float(t.realized_pnl) if t.realized_pnl else None,
                "is_paper": t.is_paper,
                "strategy_type": t.strategy_type,
                "opened_at": t.opened_at.isoformat(),
                "closed_at": t.closed_at.isoformat() if t.closed_at else None,
            }
            for t in trades
        ],
    }
