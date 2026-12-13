import os

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import AnalyzeOut, AnalyzeRequest
from packages.agents.analyst.agent import analyze_business_request
from packages.integrations.graphify.models import RetrieveRequest
from packages.integrations.graphify.retriever import retrieve_entities
from packages.platform.config import settings
from packages.platform.models import RequestAnalysis, User

router = APIRouter(prefix="/requests", tags=["requests"])


def _has_live_llm_key() -> bool:
    return bool(
        os.getenv("FEATHERLESS_API_KEY")
        or settings.featherless_api_key
        or os.getenv("PRUNE_API_KEY")
        or settings.prune_api_key
    )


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

    analysis = None
    if payload.request.strip() and _has_live_llm_key():
        try:
            analysis = analyze_business_request(
                payload.request,
                org_id=user.org_id,
                persist_records=True,
            )
        except Exception:  # noqa: BLE001
            analysis = None

    result = {
        "intent": "optimize",
        "entities": entities,
        "graph_context": graph_context,
        "summary": analysis.summary if analysis is not None else f"Interpreted request: {payload.request[:120]}",
        "suggested_actions": ["create_scenario", "run_optimization"],
    }
    if analysis is not None:
        result["problem_type"] = analysis.problem_type
        result["analysis"] = analysis.model_dump()

    ra = RequestAnalysis(org_id=user.org_id, business_id=payload.business_id, request_text=payload.request, result=result)
    db.add(ra)
    db.commit()
    db.refresh(ra)
    return AnalyzeOut(id=ra.id, result=ra.result)