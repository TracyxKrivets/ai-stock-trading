from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.services.market_data import is_kr_market_open, is_us_market_open
from app.brokers.toss.client import toss_client, TossNotConfiguredError, TossAPIError

router = APIRouter()


@router.get("/markets", tags=["Markets"])
async def list_markets(db: AsyncSession = Depends(get_db)):
    """List supported markets and their current status."""
    kr_open = is_kr_market_open()
    us_open = is_us_market_open()

    # Try to get live KR calendar from Toss API
    kr_calendar = None
    try:
        cal = await toss_client.get_kr_market_calendar()
        kr_calendar = {
            "date": cal.date,
            "previousBusinessDay": cal.previousBusinessDay,
            "nextBusinessDay": cal.nextBusinessDay,
        }
        if cal.today:
            kr_calendar["openTime"] = cal.today.openTime
            kr_calendar["closeTime"] = cal.today.closeTime
    except TossNotConfiguredError:
        pass
    except TossAPIError:
        pass

    return {
        "markets": [
            {
                "id": "KR",
                "name": "Korean Stock Market",
                "exchanges": ["KOSPI", "KOSDAQ"],
                "currency": "KRW",
                "timezone": "Asia/Seoul",
                "hours": "09:00–15:30 KST (Mon–Fri)",
                "is_open": kr_open,
                "calendar": kr_calendar,
            },
            {
                "id": "US",
                "name": "US Stock Market",
                "exchanges": ["NYSE", "NASDAQ", "AMEX"],
                "currency": "USD",
                "timezone": "America/New_York",
                "hours": "09:30–16:00 ET (Mon–Fri)",
                "is_open": us_open,
            },
        ]
    }
