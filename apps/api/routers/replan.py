import threading

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ReplanRequest
from packages.platform.jobs import execute_optimization
from packages.platform.models import OptimizationRun, User

router = APIRouter(prefix="/replan", tags=["replan"])


@router.post("")
def replan(payload: ReplanRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    old = db.query(OptimizationRun).filter(OptimizationRun.org_id == user.org_id, OptimizationRun.id == payload.run_id).first()
    if not old:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="run not found")
    new_input = dict(old.input or {})
    new_input.update(payload.changes or {})
    run = OptimizationRun(org_id=user.org_id, business_id=old.business_id, scenario_id=old.scenario_id,
                          status="queued", input=new_input)
    db.add(run)
    db.commit()
    db.refresh(run)

    def _worker():
        execute_optimization(run.id)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return {"run_id": run.id, "status": run.status}