from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ExtractOut, ExtractRequest
from packages.platform.models import Business, User

router = APIRouter(prefix="/extract", tags=["extract"])


@router.post("", response_model=ExtractOut)
def extract(payload: ExtractRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="business not found")
    raw = payload.raw_text or ""
    today = payload.today or datetime.now(timezone.utc).date().isoformat()
    return ExtractOut(
        source_kind=payload.source_kind or "text",
        raw_preview=raw[:500],
        extracted_at=datetime.now(timezone.utc).isoformat(),
        jobs=[],
        machines=payload.machines or [],
        disruptions=[],
        rules=[],
        metrics={},
        source_metadata={
            "today": today,
            "business_id": payload.business_id,
            "org_id": user.org_id,
            "length": len(raw),
        },
    )
