from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import OptimizationRunCreate, OptimizationRunOut
from packages.platform.jobs import cancel_run, execute_optimization
from packages.platform.models import OptimizationRun, Scenario, User

router = APIRouter(prefix="/optimization/runs", tags=["optimization"])


@router.post("", response_model=OptimizationRunOut)
def start_run(payload: OptimizationRunCreate, bg: BackgroundTasks,
              user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        from packages.platform.models import Business
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            raise HTTPException(status_code=400, detail="business not found")
    if payload.scenario_id:
        scen = db.query(Scenario).filter(Scenario.id == payload.scenario_id, Scenario.org_id == user.org_id).first()
        if not scen:
            raise HTTPException(status_code=400, detail="scenario not found")
        if payload.business_id and scen.business_id and scen.business_id != payload.business_id:
            raise HTTPException(status_code=400, detail="scenario does not belong to business")
    run = OptimizationRun(org_id=user.org_id, business_id=payload.business_id,
                          scenario_id=payload.scenario_id, status="queued", input=payload.input)
    db.add(run)
    db.commit()
    db.refresh(run)
    bg.add_task(execute_optimization, run.id)
    return OptimizationRunOut(id=run.id, status=run.status, result=run.result, error=run.error)


@router.get("/{run_id}", response_model=OptimizationRunOut)
def get_run(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = db.query(OptimizationRun).filter(OptimizationRun.org_id == user.org_id, OptimizationRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="not found")
    return OptimizationRunOut(id=run.id, status=run.status, result=run.result, error=run.error)


@router.post("/{run_id}/cancel")
def cancel(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    run = db.query(OptimizationRun).filter(OptimizationRun.org_id == user.org_id, OptimizationRun.id == run_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="not found")
    ok = cancel_run(run_id)
    return {"cancelled": ok}