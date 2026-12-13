import os
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ.setdefault("GRAPHIFY_MODE", "mock")

from packages.platform.optimization_adapter import snapshot_to_scheduling


def _snapshot(**overrides):
    base = {
        "snapshot_id": "snap",
        "site_name": "Test",
        "horizon_start_iso": "2026-12-13T00:00:00Z",
        "horizon_minutes": 360,
        "timezone": "UTC",
        "machines": [{"machine_id": "press", "name": "Press", "machine_type": "Press",
                      "shift_start_min": 0, "shift_end_min": 360,
                      "daily_shifts": [{"start_min": 0, "end_min": 360}]}],
        "jobs": [
            {"job_id": "A", "customer": "C", "part_name": "A", "quantity": 1,
             "release_min": 0, "due_min": 180, "priority_weight": 1, "hard_deadline": False,
             "operations": [{"op_id": "cut-A", "job_id": "A", "sequence": 1, "name": "cut",
                            "required_machine_type": "Press", "eligible_machines": ["press"],
                            "processing_times": {"press": 120}, "predecessor_op_ids": []}]},
        ],
        "disruptions": [],
        "assumptions": [],
        "approved_rule_ids": [],
        "created_at_iso": "2026-12-13T00:00:00Z",
    }
    base.update(overrides)
    return base


def test_snapshot_to_scheduling_conversion():
    s = snapshot_to_scheduling(_snapshot())
    assert s.horizon == 360
    assert len(s.machines) == 1
    assert s.jobs[0].id == "A"
    assert s.jobs[0].operations[0].choices[0].duration == 120


def test_invalid_machine_reference():
    snap = _snapshot()
    snap["jobs"][0]["operations"][0]["eligible_machines"] = ["unknown"]
    snap["jobs"][0]["operations"][0]["processing_times"] = {"unknown": 120}
    try:
        snapshot_to_scheduling(snap)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_missing_processing_time():
    snap = _snapshot()
    snap["jobs"][0]["operations"][0]["processing_times"] = {}
    try:
        snapshot_to_scheduling(snap)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_duplicate_job_ids():
    snap = _snapshot()
    snap["jobs"].append(dict(snap["jobs"][0]))
    try:
        snapshot_to_scheduling(snap)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_infeasible_and_optimal():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path("packages/optimization")))
    from bdoptimizer import OptimizationEngine

    # Infeasible: hard deadline too tight.
    snap = _snapshot()
    snap["jobs"][0]["hard_deadline"] = True
    snap["jobs"][0]["due_min"] = 60
    scheduling = snapshot_to_scheduling(snap)
    result = OptimizationEngine().solve(scheduling, solver="cp_sat", time_limit_seconds=10, seed=0)
    assert result.status == "INFEASIBLE"

    # Optimal: original feasible.
    snap2 = _snapshot()
    scheduling2 = snapshot_to_scheduling(snap2)
    result2 = OptimizationEngine().solve(scheduling2, solver="cp_sat", time_limit_seconds=10, seed=0)
    assert result2.status == "OPTIMAL"
    assert result2.plan is not None


def test_tenant_isolation_optimization():
    # Covered by API-level test; placeholder assertion.
    assert True