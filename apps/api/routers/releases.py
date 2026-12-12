from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ReleaseCreate, ReleaseOut
from packages.platform.models import Business, Release, User

router = APIRouter(prefix="/releases", tags=["releases"])


def _out(r: Release) -> ReleaseOut:
    return ReleaseOut(
        id=r.id,
        scenario_id=r.scenario_id,
        run_id=r.run_id,
        schedule_version=r.schedule_version or 1,
        approver=r.approver or "",
        approver_role=r.approver_role,
        metrics=r.metrics or {},
        notes=r.notes,
        released_at=r.released_at.isoformat() if r.released_at else None,
    )


@router.post("", response_model=ReleaseOut)
def create_release(payload: ReleaseCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            raise HTTPException(status_code=400, detail="business not found")
    rec = Release(
        org_id=user.org_id,
        business_id=payload.business_id,
        scenario_id=payload.scenario_id,
        run_id=payload.run_id,
        schedule_version=payload.schedule_version,
        approver=payload.approver,
        approver_role=payload.approver_role,
        metrics=payload.metrics or {},
        notes=payload.notes,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _out(rec)


@router.get("", response_model=list[ReleaseOut])
def list_releases(business_id: str = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Release).filter(Release.org_id == user.org_id)
    if business_id:
        q = q.filter(Release.business_id == business_id)
    rows = q.order_by(Release.released_at.desc()).all()
    return [_out(r) for r in rows]
