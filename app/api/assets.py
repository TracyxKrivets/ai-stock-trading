from fastapi import APIRouter, Depends, Query, BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.asset import Asset
from app.services.market_data import sync_assets_from_toss
from app.brokers.toss.client import ALL_MARKETS

router = APIRouter()


@router.get("/assets", tags=["Assets"])
async def list_assets(
    market: str | None = Query(None, description="KR or US"),
    db: AsyncSession = Depends(get_db),
):
    """List tracked assets. Use POST /assets/sync to populate from Toss."""
    stmt = select(Asset).where(Asset.is_active == True)
    if market:
        stmt = stmt.where(Asset.market == market.upper())
    result = await db.execute(stmt)
    assets = result.scalars().all()
    return {
        "count": len(assets),
        "hint": "No assets? Call POST /assets/sync to load from Toss Securities.",
        "assets": [
            {
                "id": a.id,
                "symbol": a.symbol,
                "name": a.name,
                "market": a.market,
                "asset_type": a.asset_type,
                "currency": a.currency,
            }
            for a in assets
        ],
    }


@router.post("/assets/sync", tags=["Assets"])
async def sync_assets(
    background_tasks: BackgroundTasks,
    markets: str = Query(
        "KOSPI,KOSDAQ",
        description=f"Comma-separated markets to sync. Available: {','.join(ALL_MARKETS)}",
    ),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch the full listed stock universe from Toss Securities and store in the database.
    Runs in the background — large markets (NASDAQ) may take a few seconds.
    """
    market_list = [m.strip().upper() for m in markets.split(",") if m.strip()]
    invalid = [m for m in market_list if m not in ALL_MARKETS]
    if invalid:
        return {"error": f"Invalid markets: {invalid}. Valid: {ALL_MARKETS}"}

    async def _sync():
        for market in market_list:
            await sync_assets_from_toss(db, market)

    background_tasks.add_task(_sync)
    return {
        "status": "syncing",
        "markets": market_list,
        "message": "Asset sync started in background. Check GET /assets in a few seconds.",
    }


@router.get("/assets/{symbol}", tags=["Assets"])
async def get_asset(symbol: str, db: AsyncSession = Depends(get_db)):
    """Get details for a specific asset."""
    result = await db.execute(select(Asset).where(Asset.symbol == symbol.upper()))
    asset = result.scalar_one_or_none()
    if not asset:
        return {"error": f"Asset '{symbol}' not found. Try POST /assets/sync first."}
    return {
        "id": asset.id,
        "symbol": asset.symbol,
        "name": asset.name,
        "market": asset.market,
        "asset_type": asset.asset_type,
        "currency": asset.currency,
        "is_active": asset.is_active,
    }
