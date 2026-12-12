from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from apps.api.deps import get_current_user, get_db
from apps.api.schemas import RulePropose, RuleOut
from packages.platform.audit import log_action
from packages.platform.models import User
from packages.rules.service import (
    approve_rule,
    detect_conflicts,
    get_rule,
    list_rules,
    propose_rule,
    reject_rule,
    rollback_rule,
)

router = APIRouter(prefix="/rules", tags=["rules"])


def _out(r):
    return RuleOut(id=r.id, name=r.name, description=r.description, condition=r.condition or {},
                   action=r.action or {}, status=r.status, version=r.version)


@router.post("", response_model=RuleOut)
def propose(payload: RulePropose, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.business_id:
        from packages.platform.models import Business
        biz = db.query(Business).filter(Business.id == payload.business_id, Business.org_id == user.org_id).first()
        if not biz:
            from fastapi import HTTPException
            raise HTTPException(status_code=400, detail="business not found")
    rule = propose_rule(db, user.org_id, payload.dict(), created_by=user.id)
    log_action(user.org_id, user.id, "rule.proposed", "rule", rule.id, {"name": rule.name})
    return _out(rule)


@router.get("", response_model=list[RuleOut])
def list_all(business_id: str = None, status: str = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = list_rules(db, user.org_id, business_id=business_id, status=status)
    return [_out(r) for r in rows]


@router.post("/{rule_id}/approve", response_model=RuleOut)
def approve(rule_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rule = approve_rule(db, user.org_id, rule_id, user.id)
    if not rule:
        raise HTTPException(status_code=404, detail="not found")
    log_action(user.org_id, user.id, "rule.approved", "rule", rule.id)
    return _out(rule)


@router.post("/{rule_id}/reject", response_model=RuleOut)
def reject(rule_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rule = reject_rule(db, user.org_id, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="not found")
    return _out(rule)


@router.post("/{rule_id}/rollback", response_model=RuleOut)
def rollback(rule_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rule = rollback_rule(db, user.org_id, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="not found")
    log_action(user.org_id, user.id, "rule.rolled_back", "rule", rule.id)
    return _out(rule)


@router.get("/conflicts")
def conflicts(business_id: str = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"conflicts": detect_conflicts(db, user.org_id, business_id=business_id)}