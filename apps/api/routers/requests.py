from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import AnalyzeRequest, AnalyzeOut
from packages.platform.models import RequestAnalysis, User

router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("/analyze", response_model=AnalyzeOut)
def analyze(payload: AnalyzeRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    result = {
        "intent": "optimize",
        "entities": [],
        "summary": f"Interpreted request: {payload.request[:120]}",
        "suggested_actions": ["create_scenario", "run_optimization"],
    }
    ra = RequestAnalysis(org_id=user.org_id, business_id=payload.business_id, request_text=payload.request, result=result)
    db.add(ra)
    db.commit()
    db.refresh(ra)
    return AnalyzeOut(id=ra.id, result=ra.result)