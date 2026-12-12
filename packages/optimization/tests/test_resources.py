import json
from itertools import permutations
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from bdoptimizer import OptimizationEngine, PlanningSpec, Scheduling, measure, schedule_bounds
from bdoptimizer.resources import audit_resources
from benchmarks.jobshop import instances

engine = OptimizationEngine()


def data():
    return json.loads((Path(__file__).parents[1] / "examples/advanced/resources.json").read_text())


def solve(payload):
    return engine.solve(PlanningSpec.model_validate(payload))


def test_benchmarks():
    expected = {"la01": 666, "ft06": 55, "la02": 655}
    for name, p in instances():
        result = engine.solve(p)
        assert schedule_bounds(p)["makespan"] <= expected[name]
        assert result.status == "OPTIMAL" and result.validation_report.passed
        assert result.objective_value == expected[name]
    assert schedule_bounds(dict(instances())["la01"])["makespan"] == 666


def test_setup_and_material():
    spec = PlanningSpec.model_validate(data())
    r = engine.solve(spec)
    s = r.solutions[0]
    assert (s.setups[0].start, s.setups[0].end) == (13, 17)
    assert s.metrics["makespan"] == 25 and s.metrics["weighted_tardiness"] == 17
    assert next(a.start for a in s.plan.assignments if a.operation == "C") == 11
    # Deliberately corrupt one property at a time, independent of solver tie breaking.
    for word, starts in [
        ("slot", {"B": 13, "C": 19}),
        ("workforce", {"B": 17}),
        ("stock", {"C": 10}),
    ]:
        assignments = []
        for a in s.plan.assignments:
            start = starts.get(a.operation, a.start)
            assignments.append(
                a.model_copy(update={"start": start, "end": start + a.end - a.start})
            )
        plan = s.plan.model_copy(update={"assignments": tuple(assignments)})
        assert any(word in err for err in audit_resources(spec.problem, plan, spec.constraints)[0])
        with pytest.raises(ValueError):
            measure(spec, plan)


def test_insufficient_stock_and_absence():
    p = data()
    p["constraints"][2]["receipts"][0]["units"] = 1
    r = solve(p)
    assert r.status == "INFEASIBLE" and r.conflict.rule_ids == ("boxes",)
    p = data()
    p["constraints"][1]["absences"] = [{"start": 0, "end": 60, "units": 1}]
    assert solve(p).conflict.rule_ids == ("team",)


def test_optional_machine_and_adjacency():
    p = data()
    p["constraints"] = p["constraints"][:1]
    jobs = p["problem"]["jobs"]
    jobs[1]["operations"][0]["choices"] = [{"machine": "line", "duration": 2}]
    r = solve(p)
    s = r.solutions[0]
    assert s.metrics["setup_minutes"] == 0
    assert [a.operation for a in sorted(s.plan.assignments, key=lambda a: a.start)] == [
        "A",
        "C",
        "B",
    ]
    for op in jobs[0]["operations"]:
        op["choices"].append({"machine": "packing", "duration": 1})
    r = solve(p)
    assert r.status == "OPTIMAL" and r.solutions[0].metrics["setup_minutes"] == 0


def test_contract_errors():
    for i, field, value in [
        (0, "after", "A"),
        (0, "machine", "bad"),
        (1, "usage", [{"operation": "bad", "units": 1}]),
        (1, "absences", [{"start": 5, "end": 12, "units": 2}]),
        (1, "absences", [{"start": 4, "end": 4, "units": 1}]),
        (2, "receipts", [{"at": 61, "units": 5}]),
    ]:
        p = data()
        p["constraints"][i][field] = value
        with pytest.raises(ValidationError):
            solve(p)


@settings(max_examples=36, deadline=None, derandomize=True)
@given(
    st.lists(st.integers(1, 5), min_size=3, max_size=3),
    st.lists(st.integers(0, 5), min_size=6, max_size=6),
    st.lists(st.integers(0, 10), min_size=3, max_size=3),
)
def test_changeover_oracle(durations, delays, due):
    tasks = list(range(3))
    transition = dict(zip(permutations(tasks, 2), delays, strict=True))
    jobs = [
        {
            "id": str(i),
            "due": due[i],
            "operations": [{"id": str(i), "choices": [{"machine": "M", "duration": durations[i]}]}],
        }
        for i in tasks
    ]
    problem = Scheduling.model_validate(
        {"problem_type": "scheduling", "machines": [{"id": "M"}], "horizon": 30, "jobs": jobs}
    )
    rules = [
        {
            "type": "changeover",
            "machine": "M",
            "id": str(k),
            "before": str(i),
            "after": str(j),
            "minutes": t,
        }
        for k, ((i, j), t) in enumerate(transition.items())
        if t
    ]

    def score(order):
        time = late = 0
        for k, i in enumerate(order):
            time += durations[i] + (transition[order[k - 1], i] if k else 0)
            late += max(0, time - due[i])
        return late, time

    optimum = min(map(score, permutations(tasks)))
    r = solve(
        {
            "schema_version": "1.1",
            "problem": problem,
            "constraints": rules,
            "objectives": ["weighted_tardiness", "makespan"],
        }
    )
    assert r.status == "OPTIMAL"
    assert tuple(t.value for t in r.solutions[0].tiers) == optimum
    assert r.lower_bounds["weighted_tardiness"] <= optimum[0]
