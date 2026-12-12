import time
from datetime import datetime, timezone

from packages.platform.config import settings
from packages.platform.db import SessionLocal
from packages.platform.models import OptimizationRun


def _now():
    return datetime.now(timezone.utc)


def execute_optimization(run_id: str) -> None:
    db = SessionLocal()
    try:
        run = db.query(OptimizationRun).filter(OptimizationRun.id == run_id).first()
        if not run:
            return
        if run.status in ("cancelled", "completed", "failed"):
            return
        run.status = "running"
        run.started_at = _now()
        db.commit()

        start = time.time()
        # Simulated optimization work
        result = {
            "plan": {
                "objective": "maximize_profit",
                "variables": run.input or {},
            },
            "metrics": {"expected_profit": 1000.0, "risk": 0.1},
            "summary": "Optimization completed",
        }
        # simulate processing time
        time.sleep(0.2)
        if time.time() - start > settings.job_timeout_seconds:
            raise TimeoutError("job exceeded timeout")

        # cancellation check
        db.refresh(run)
        if run.status == "cancelled":
            run.finished_at = _now()
            db.commit()
            return

        run.status = "completed"
        run.result = result
        run.finished_at = _now()
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        run = db.query(OptimizationRun).filter(OptimizationRun.id == run_id).first()
        if run:
            run.retry_count = (run.retry_count or 0) + 1
            if run.retry_count <= settings.max_retries and run.status != "cancelled":
                run.status = "queued"
            else:
                run.status = "failed"
                run.error = str(exc)
                run.finished_at = _now()
            db.commit()
    finally:
        db.close()


def cancel_run(run_id: str) -> bool:
    db = SessionLocal()
    try:
        run = db.query(OptimizationRun).filter(OptimizationRun.id == run_id).first()
        if not run:
            return False
        if run.status in ("completed", "failed"):
            return False
        run.status = "cancelled"
        run.finished_at = _now()
        db.commit()
        return True
    finally:
        db.close()