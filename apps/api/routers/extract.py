import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import ExtractOut, ExtractRequest
from packages.agents.extraction.agent import extract_business_rules
from packages.platform.config import settings
from packages.platform.models import Business, User

router = APIRouter(prefix="/extract", tags=["extract"])


def _has_live_llm_key() -> bool:
    return bool(
        os.getenv("FEATHERLESS_API_KEY")
        or settings.featherless_api_key
        or os.getenv("PRUNE_API_KEY")
        or settings.prune_api_key
    )


@router.post("", response_model=ExtractOut)
def extract(payload: ExtractRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="business not found")
    raw = payload.raw_text or ""
    today = payload.today or datetime.now(timezone.utc).date().isoformat()
    extracted_rules: list[dict] = []
    unsupported_rules: list[str] = []
    if raw.strip() and _has_live_llm_key():
        try:
            extraction = extract_business_rules(
                raw,
                "scheduling",
                org_id=user.org_id,
                persist_records=True,
            )
            extracted_rules = [rule.model_dump() for rule in extraction.rules]
            unsupported_rules = list(extraction.unsupported_rules)
        except Exception:  # noqa: BLE001
            extracted_rules = []
            unsupported_rules = []

    return ExtractOut(
        source_kind=payload.source_kind or "text",
        raw_preview=raw[:500],
        extracted_at=datetime.now(timezone.utc).isoformat(),
        jobs=[],
        machines=payload.machines or [],
        disruptions=[],
        rules=extracted_rules,
        metrics={},
        source_metadata={
            "today": today,
            "business_id": payload.business_id,
            "org_id": user.org_id,
            "length": len(raw),
            "unsupported_rules": unsupported_rules,
        },
    )
