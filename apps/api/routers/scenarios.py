from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ScenarioCompareRequest, ScenarioCreate, ScenarioOut
from packages.platform.models import Scenario, User

router = APIRouter(prefix="/scenarios", tags=["scenarios"])


@router.post("", response_model=ScenarioOut)
def create_scenario(payload: ScenarioCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        from packages.platform.models import Business
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="business not found")
    s = Scenario(org_id=user.org_id, business_id=payload.business_id, name=payload.name, plan=payload.plan)
    db.add(s)
    db.commit()
    db.refresh(s)
    return ScenarioOut(id=s.id, name=s.name, plan=s.plan or {})


@router.get("", response_model=list[ScenarioOut])
def list_scenarios(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Scenario).filter(Scenario.org_id == user.org_id).all()
    return [ScenarioOut(id=s.id, name=s.name, plan=s.plan or {}) for s in rows]


@router.post("/compare")
def compare(payload: ScenarioCompareRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Scenario).filter(Scenario.org_id == user.org_id, Scenario.id.in_(payload.scenario_ids)).all()
    return {"scenarios": [{"id": s.id, "name": s.name, "plan": s.plan or {}} for s in rows],
            "comparison": "basic diff not implemented"}


@router.post("/replan", include_in_schema=False)
def replan_placeholder():
    return {}