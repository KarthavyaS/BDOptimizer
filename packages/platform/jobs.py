import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

_ROOT = Path(__file__).resolve().parents[2]
_OPT_DIR = _ROOT / "packages" / "optimization"
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_OPT_DIR) not in sys.path:
    sys.path.insert(0, str(_OPT_DIR))

from packages.platform.config import settings
from packages.platform.db import SessionLocal
from packages.platform.models import OptimizationRun, Scenario

try:
    from packages.platform.optimization_adapter import snapshot_to_scheduling
except ImportError:  # pragma: no cover
    try:
        from optimization_adapter import snapshot_to_scheduling  # type: ignore
    except ImportError:
        snapshot_to_scheduling = None  # type: ignore

try:
    from bdoptimizer import OptimizationEngine, Scheduling
    from bdoptimizer.scheduling import Scheduling as _Scheduling
except Exception:  # pragma: no cover
    OptimizationEngine = None  # type: ignore
    Scheduling = None  # type: ignore

try:
    from pydantic import BaseModel
except Exception:  # pragma: no cover
    BaseModel = object  # type: ignore


def _now():
    return datetime.now(timezone.utc)


def _is_transient(exc: Exception) -> bool:
    # Infrastructure / transient failures are retried; validation and
    # infeasibility are not (they are returned as results, not exceptions).
    return isinstance(exc, (RuntimeError, OSError, ConnectionError, TimeoutError, ValueError))


def _extract_inputs(run, db):
    inp = run.input or {}
    if not isinstance(inp, dict):
        inp = {}
    snapshot = None
    spec: Dict[str, Any] = {}
    mode = None
    scheduling_input = None

    if isinstance(inp.get("scheduling"), dict):
        scheduling_input = inp["scheduling"]
    elif isinstance(inp.get("problem"), dict) and inp.get("problem", {}).get("problem_type") == "scheduling":
        scheduling_input = inp["problem"]
    elif isinstance(inp, dict) and inp.get("problem_type") == "scheduling":
        scheduling_input = inp

    if isinstance(inp.get("snapshot"), dict):
        snapshot = inp["snapshot"]
    if isinstance(inp.get("spec"), dict):
        spec = inp["spec"]
    if isinstance(inp.get("mode"), str):
        mode = inp["mode"]

    if snapshot is None and run.scenario_id:
        scen = db.query(Scenario).filter(Scenario.id == run.scenario_id).first()
        if scen and isinstance(scen.plan, dict):
            plan = scen.plan
            if isinstance(plan.get("snapshot"), dict):
                snapshot = plan["snapshot"]
            if isinstance(plan.get("spec"), dict):
                spec = plan["spec"]
            if isinstance(plan.get("mode"), str):
                mode = plan["mode"]

    # Allow the input itself to be a snapshot.
    if snapshot is None and scheduling_input is None and isinstance(inp, dict) and "machines" in inp and "jobs" in inp:
        snapshot = inp

    objective = None
    if isinstance(spec, dict) and isinstance(spec.get("objective"), str):
        objective = spec["objective"]
    if isinstance(inp.get("objective"), str):
        objective = inp["objective"]

    return snapshot, spec, mode, scheduling_input, objective


def _to_scheduling(run, db):
    snapshot, spec, mode, scheduling_input, objective = _extract_inputs(run, db)
    if scheduling_input is not None:
        if Scheduling is None:
            raise RuntimeError("optimization engine is not available")
        return Scheduling.model_validate(scheduling_input)
    if snapshot is None:
        raise ValueError("optimization run is missing an input snapshot")
    if snapshot_to_scheduling is None:
        raise RuntimeError("optimization adapter is not available")
    return snapshot_to_scheduling(snapshot, spec=spec, mode=mode, objective=objective)


def _serialize_result(result, run) -> Dict[str, Any]:
    plan = None
    if getattr(result, "plan", None) is not None:
        try:
            plan = result.plan.model_dump()
        except Exception:
            plan = result.plan
    validation_report = None
    vr = getattr(result, "validation_report", None)
    if vr is not None:
        try:
            validation_report = vr.model_dump()
        except Exception:
            validation_report = vr
    options = getattr(result, "options", None)
    if options is not None:
        try:
            options = options.model_dump()
        except Exception:
            pass
    checked = getattr(result, "plan", None) is not None
    if vr is not None:
        try:
            checked = checked and bool(vr.passed)
        except Exception:
            pass
    return {
        "checked": checked,
        "status": getattr(result, "status", None),
        "reason": getattr(result, "reason", ""),
        "plan": plan,
        "validation_report": validation_report,
        "objective_value": getattr(result, "objective_value", None),
        "best_bound": getattr(result, "best_bound", None),
        "elapsed_seconds": getattr(result, "elapsed_seconds", 0.0),
        "input_sha256": getattr(result, "input_sha256", None),
        "solver": getattr(result, "solver", None),
        "solver_engine": getattr(result, "solver", None) or "cp_sat",
        "options": options,
        "baseline_objective": getattr(result, "baseline_objective", None),
        "optimality_gap": getattr(result, "optimality_gap", None),
        "created_at": run.created_at.isoformat() if getattr(run, "created_at", None) else None,
        "started_at": run.started_at.isoformat() if getattr(run, "started_at", None) else None,
    }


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

        max_retries = int(getattr(settings, "max_retries", 0) or 0)
        timeout_seconds = float(getattr(settings, "job_timeout_seconds", 300) or 300)
        seed = 0

        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            db.refresh(run)
            if run.status == "cancelled":
                run.finished_at = _now()
                db.commit()
                return

            run.retry_count = attempt
            db.commit()

            try:
                scheduling = _to_scheduling(run, db)

                if OptimizationEngine is None:
                    raise RuntimeError("optimization engine is not available")

                engine = OptimizationEngine()
                result = engine.solve(
                    scheduling,
                    solver="cp_sat",
                    time_limit_seconds=timeout_seconds,
                    seed=seed,
                )

                # Enforce the configured timeout even if the solver returned.
                if float(getattr(result, "elapsed_seconds", 0.0) or 0.0) > timeout_seconds + 1e-9:
                    raise TimeoutError("job exceeded timeout")

                db.refresh(run)
                if run.status == "cancelled":
                    run.finished_at = _now()
                    db.commit()
                    return

                # Retry transient solver failures when attempts remain.
                status = getattr(result, "status", None)
                if status in ("SOLVER_ERROR", "UNKNOWN") and attempt < max_retries:
                    last_exc = RuntimeError(getattr(result, "reason", None) or "solver error")
                    continue

                run.status = "completed" if status not in ("SOLVER_ERROR", "UNKNOWN") else "failed"
                run.result = _serialize_result(result, run)
                if run.status == "failed":
                    run.error = getattr(result, "reason", None) or "solver error"
                run.finished_at = _now()
                db.commit()
                return
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                db.rollback()
                run = db.query(OptimizationRun).filter(OptimizationRun.id == run_id).first()
                if not run:
                    return
                if run.status == "cancelled":
                    run.finished_at = _now()
                    db.commit()
                    return
                if attempt >= max_retries or not _is_transient(exc):
                    run.status = "failed"
                    run.error = str(exc)
                    run.finished_at = _now()
                    db.commit()
                    return
                # Retry: keep queued/running for next attempt.
                run.status = "running"
                run.started_at = run.started_at or _now()
                db.commit()
                continue

        # Exhausted retries.
        if last_exc is not None:
            run = db.query(OptimizationRun).filter(OptimizationRun.id == run_id).first()
            if run and run.status not in ("cancelled", "completed"):
                run.status = "failed"
                run.error = str(last_exc)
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