from datetime import datetime, timezone

from sqlalchemy.orm import Session

from packages.platform.models import Rule


def propose_rule(db: Session, org_id: str, data: dict, created_by: str = None) -> Rule:
    rule = Rule(
        org_id=org_id,
        business_id=data.get("business_id"),
        name=data["name"],
        description=data.get("description"),
        condition=data.get("condition", {}),
        action=data.get("action", {}),
        status="proposed",
        version=1,
        created_by=created_by,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


def list_rules(db: Session, org_id: str, business_id: str = None, status: str = None):
    q = db.query(Rule).filter(Rule.org_id == org_id)
    if business_id:
        q = q.filter(Rule.business_id == business_id)
    if status:
        q = q.filter(Rule.status == status)
    return q.order_by(Rule.created_at.desc()).all()


def get_rule(db: Session, org_id: str, rule_id: str) -> Rule:
    return db.query(Rule).filter(Rule.org_id == org_id, Rule.id == rule_id).first()


def approve_rule(db: Session, org_id: str, rule_id: str, approved_by: str) -> Rule:
    rule = get_rule(db, org_id, rule_id)
    if not rule:
        return None
    rule.status = "approved"
    rule.approved_by = approved_by
    rule.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rule)
    return rule


def reject_rule(db: Session, org_id: str, rule_id: str) -> Rule:
    rule = get_rule(db, org_id, rule_id)
    if not rule:
        return None
    rule.status = "rejected"
    rule.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(rule)
    return rule


def rollback_rule(db: Session, org_id: str, rule_id: str) -> Rule:
    rule = get_rule(db, org_id, rule_id)
    if not rule:
        return None
    # create new version reverting to parent if exists
    parent = None
    if rule.parent_id:
        parent = get_rule(db, org_id, rule.parent_id)
    new = Rule(
        org_id=org_id,
        business_id=rule.business_id,
        name=rule.name,
        description=rule.description,
        condition=(parent.condition if parent else rule.condition),
        action=(parent.action if parent else rule.action),
        status="approved",
        version=rule.version + 1,
        parent_id=rule.id,
        created_by=rule.created_by,
    )
    rule.status = "rolled_back"
    db.add(new)
    db.commit()
    db.refresh(new)
    return new


def detect_conflicts(db: Session, org_id: str, business_id: str = None):
    rules = list_rules(db, org_id, business_id=business_id, status="approved")
    conflicts = []
    names = {}
    for r in rules:
        if r.name in names:
            conflicts.append({"rule_a": names[r.name], "rule_b": r.id, "reason": "duplicate name"})
        names[r.name] = r.id
    return conflicts