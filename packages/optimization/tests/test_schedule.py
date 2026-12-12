from itertools import permutations
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from bdoptimizer import OptimizationEngine, Schedule, Scheduling, check_schedule

engine = OptimizationEngine()
original = engine.load(Path(__file__).parents[1] / "examples/scheduling.json")


def spec(**changes):
    return Scheduling.model_validate(original.model_dump() | changes)


def test_disruption_and_frozen():
    p = spec(machines=[{"id": "press"}])
    result = engine.solve(p)
    assert result.objective_value == 0
    assert result.validation_report.passed
    r = engine.solve(original)
    assert r.objective_value == 120
    assert r.plan.assignments[1].start == 60
    fixed = spec(frozen=[{"operation": "cut-A", "machine": "press", "start": 60, "end": 180}])
    assert engine.solve(fixed).objective_value == 180
    assert not check_schedule(fixed, r.plan).passed
    assert not check_schedule(original, result.plan).passed


def test_deadlines():
    jobs = [j.model_dump() | {"deadline": j.due} for j in original.jobs]
    assert engine.solve(spec(jobs=jobs)).status == "INFEASIBLE"
    jobs[0]["release"] = 100
    assert "Job A" in engine.solve(spec(jobs=jobs)).reason
    with pytest.raises(ValueError, match="requires"):
        engine.solve(original, solver="highs")


def test_flexible():
    jobs = [
        {
            "id": "urgent",
            "release": 5,
            "due": 100,
            "operations": [
                {
                    "id": "cut",
                    "choices": [
                        {"machine": "press", "duration": 10},
                        {"machine": "spare", "duration": 20},
                    ],
                },
                {"id": "finish", "choices": [{"machine": "spare", "duration": 5}]},
            ],
        }
    ]
    p = spec(jobs=jobs, machines=[*original.machines, {"id": "spare"}], objective="makespan")
    r = engine.solve(p)
    assert r.objective_value == 30
    assert r.plan.assignments[0].machine == "spare"
    first, second = r.plan.assignments
    for bad in (
        (),
        (first, first),
        (first, second.model_copy(update={"start": 24, "end": 29})),
        (first.model_copy(update={"machine": "unknown"}), second),
        (first, second.model_copy(update={"operation": "x"})),
    ):
        assert not check_schedule(p, Schedule(assignments=bad)).passed
    assert not check_schedule(p, r.plan, 31).passed


def test_scheduling_contracts():
    with pytest.raises(ValidationError):
        spec(machines=[{"id": "missing"}])
    with pytest.raises(ValidationError):
        spec(
            machines=[
                {"id": "press", "outages": [{"start": 2, "end": 100}, {"start": 5, "end": 10}]}
            ]
        )
    with pytest.raises(ValidationError):
        spec(frozen=[{"operation": "cut-A", "machine": "press", "start": 0, "end": 100}])


@settings(max_examples=40, deadline=None, derandomize=True)
@given(
    st.lists(
        st.tuples(st.integers(1, 6), st.integers(0, 20), st.integers(1, 5)), min_size=1, max_size=5
    )
)
def test_tardiness_oracle(data):
    jobs = [
        {
            "id": str(i),
            "due": due,
            "weight": w,
            "operations": [{"id": str(i), "choices": [{"machine": "press", "duration": duration}]}],
        }
        for i, (duration, due, w) in enumerate(data)
    ]
    p = spec(jobs=jobs, machines=[{"id": "press"}])

    def score(sequence):
        finish = total = 0
        for duration, due, w in sequence:
            finish += duration
            total += max(0, finish - due) * w
        return total

    r = engine.solve(p)
    assert r.status == "OPTIMAL"
    assert r.objective_value == min(map(score, permutations(data)))
