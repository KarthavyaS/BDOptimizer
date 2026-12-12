from pathlib import Path

import pytest
from pydantic import ValidationError

from bdoptimizer import OptimizationEngine, Scheduling, check_schedule

engine = OptimizationEngine()
base = engine.load(Path(__file__).parents[1] / "examples/production_delivery.json")


def test_dispatch_sequence():
    r = engine.solve(base)
    assert r.status == "OPTIMAL" and r.objective_value == 15
    assert r.baseline_objective == 30
    assert r.baseline_improvement_percent == 50
    tasks = {a.operation: a for a in r.plan.assignments}
    assert tasks["produce-B"].end <= tasks["produce-A"].start
    assert tasks["trip-B"].end <= tasks["trip-A"].start
    assert tasks["trip-A"].end - 45 == 135
    a_first = Scheduling.model_validate(
        base.model_dump()
        | {"frozen": [{"operation": "produce-A", "machine": "line", "start": 0, "end": 60}]}
    )
    assert engine.solve(a_first).objective_value == 30


def test_early_start_and_delivery_deadlines():
    hard = Scheduling.model_validate(
        base.model_dump() | {"jobs": [j.model_dump() | {"deadline": j.due} for j in base.jobs]}
    )
    assert engine.solve(hard).status == "INFEASIBLE"
    assert not check_schedule(hard, engine.solve(base).plan).passed
    # Shift the origin back 15 minutes. Van remains unavailable until 08:00.
    early = Scheduling.model_validate(
        hard.model_dump()
        | {
            "machines": [{"id": "line"}, {"id": "van", "outages": [{"start": 0, "end": 15}]}],
            "jobs": [
                j.model_dump() | {"deadline": j.due + 15, "due": j.due + 15} for j in base.jobs
            ],
        }
    )
    assert engine.solve(early).objective_value == 0
    with pytest.raises(ValidationError):
        Scheduling.model_validate(
            base.model_dump() | {"jobs": [base.jobs[0].model_dump() | {"return_minutes": 90}]}
        )
