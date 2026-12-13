from packages.platform.db import SessionLocal
from packages.platform.models import AuditLog


def log_action(org_id, user_id, action, resource_type=None, resource_id=None, details=None):
    db = SessionLocal()
    try:
        entry = AuditLog(
            org_id=org_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
        )
        db.add(entry)
        db.commit()
    finally:
        db.close()