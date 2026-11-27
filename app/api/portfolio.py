from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.portfolio import Portfolio

router = APIRouter()


@router.get("/portfolio", tags=["Portfolio"])
async def get_portfolio(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Portfolio).where(Portfolio.is_active == True))
    portfolios = result.scalars().all()
    return {
        "portfolios": [
            {
                "id": p.id,
                "name": p.name,
                "is_paper": p.is_paper,
                "currency": p.currency,
                "initial_capital": float(p.initial_capital),
                "cash_balance": float(p.cash_balance),
            }
            for p in portfolios
        ]
    }
