from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from packages.platform.models import UsageRecord, User

router = APIRouter(prefix="/usage", tags=["usage"])


@router.get("")
def get_usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(UsageRecord).filter(UsageRecord.org_id == user.org_id).all()
    total_in = sum(r.tokens_in or 0 for r in rows)
    total_out = sum(r.tokens_out or 0 for r in rows)
    total_cost = sum(r.cost or 0.0 for r in rows)
    by_provider = {}
    for r in rows:
        by_provider.setdefault(r.provider, {"tokens_in": 0, "tokens_out": 0, "cost": 0.0, "calls": 0})
        by_provider[r.provider]["tokens_in"] += r.tokens_in or 0
        by_provider[r.provider]["tokens_out"] += r.tokens_out or 0
        by_provider[r.provider]["cost"] += r.cost or 0.0
        by_provider[r.provider]["calls"] += 1
    return {"total_tokens_in": total_in, "total_tokens_out": total_out, "total_cost": total_cost,
            "calls": len(rows), "by_provider": by_provider}