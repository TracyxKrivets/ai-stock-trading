from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.risk_event import RiskEvent
from app.risk.manager import risk_manager

router = APIRouter()


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

@router.get("/risk", tags=["Risk"])
async def get_risk_status(db: AsyncSession = Depends(get_db)):
    """
    Return current risk state: emergency stop flag, daily/weekly P&L,
    configured limits, and the 10 most recent risk events from the DB.
    """
    result = await db.execute(
        select(RiskEvent).order_by(RiskEvent.created_at.desc()).limit(10)
    )
    events = result.scalars().all()

    status = risk_manager.get_status()
    status["recent_events"] = [
        {
            "id": e.id,
            "event_type": e.event_type,
            "severity": e.severity,
            "description": e.description,
            "threshold_value": float(e.threshold_value) if e.threshold_value is not None else None,
            "actual_value": float(e.actual_value) if e.actual_value is not None else None,
            "action_taken": e.action_taken,
            "created_at": e.created_at.isoformat(),
        }
        for e in events
    ]
    return status


# ---------------------------------------------------------------------------
# Emergency stop
# ---------------------------------------------------------------------------

class EmergencyStopRequest(BaseModel):
    reason: str = "Manual trigger"


@router.post("/risk/emergency-stop", tags=["Risk"])
async def trigger_emergency_stop(
    body: EmergencyStopRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Activate the emergency stop — immediately halts all paper trading.
    Provide a reason so the event log is useful.
    """
    if not body.reason.strip():
        raise HTTPException(status_code=400, detail="reason must not be empty")

    await risk_manager.trigger_emergency_stop(body.reason.strip(), db)
    return {
        "emergency_stop": True,
        "reason": body.reason.strip(),
        "message": "Emergency stop activated. All trading halted.",
    }


@router.post("/risk/emergency-stop/reset", tags=["Risk"])
async def reset_emergency_stop(db: AsyncSession = Depends(get_db)):
    """
    Clear the emergency stop and allow trading to resume.
    Only call this after the underlying issue has been resolved.
    """
    from app.risk.state import risk_state

    if not risk_state.emergency_stop:
        raise HTTPException(status_code=400, detail="Emergency stop is not currently active")

    await risk_manager.reset_emergency_stop(db)
    return {
        "emergency_stop": False,
        "message": "Emergency stop cleared. Trading may resume.",
    }
