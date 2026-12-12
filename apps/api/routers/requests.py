from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import AnalyzeRequest, AnalyzeOut
from packages.integrations.graphify.models import RetrieveRequest
from packages.integrations.graphify.retriever import retrieve_entities
from packages.platform.models import RequestAnalysis, User

router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("/analyze", response_model=AnalyzeOut)
def analyze(payload: AnalyzeRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    graph_context = {}
    entities = []
    if payload.business_id:
        try:
            rr = retrieve_entities(db, user.org_id, RetrieveRequest(business_id=payload.business_id, query=payload.request, limit=20))
            entities = [e.model_dump() for e in rr.entities]
            graph_context = {
                "entities": entities,
                "relationships": [r.model_dump() for r in rr.relationships],
                "evidence": rr.evidence,
                "source_refs": rr.source_refs,
                "confidence": rr.confidence,
            }
        except Exception:  # noqa: BLE001
            graph_context = {}

    result = {
        "intent": "optimize",
        "entities": entities,
        "graph_context": graph_context,
        "summary": f"Interpreted request: {payload.request[:120]}",
        "suggested_actions": ["create_scenario", "run_optimization"],
    }
    ra = RequestAnalysis(org_id=user.org_id, business_id=payload.business_id, request_text=payload.request, result=result)
    db.add(ra)
    db.commit()
    db.refresh(ra)
    return AnalyzeOut(id=ra.id, result=ra.result)