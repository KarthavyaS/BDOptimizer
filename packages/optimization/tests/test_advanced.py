import json
import sys
from itertools import product
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from bdoptimizer import OBJECTIVES, OptimizationEngine, PlanningSpec, advanced, measure
from bdoptimizer.__main__ import main

engine = OptimizationEngine()
examples = Path(__file__).parents[1] / "examples"


def data(name):
    return json.loads((examples / "advanced" / (name + ".json")).read_text())


def solve(spec, **kwargs):
    return engine.solve(PlanningSpec.model_validate(spec), **kwargs)


@pytest.mark.parametrize("file", sorted(examples.glob("*.json")), ids=lambda f: f.stem)
def test_registered_objectives(file):
    p = engine.load(file)
    goals = list(OBJECTIVES[p.problem_type])
    if p.problem_type == "scheduling":
        goals.remove(p.objective)
        goals.insert(0, p.objective)
    spec = PlanningSpec(schema_version="1.1", problem=p, objectives=tuple(goals))
    result = engine.solve(spec)
    assert result.complete and result.status == "OPTIMAL"
    a = result.solutions[0]
    assert a.metrics == measure(spec, a.plan)[0]
    assert set(a.metrics) == set(OBJECTIVES[p.problem_type])
    assert [a.metrics[t.objective] for t in a.tiers] == [t.lower_bound for t in a.tiers]
    assert a.metrics[spec.objectives[0]] == engine.solve(p).objective_value


def test_priorities_and_frontier():
    p = data("pareto")
    r = solve(p)
    assert r.complete and [
        (s.metrics["shipping_cost"], s.metrics["shortage_units"]) for s in r.solutions
    ] == [(0, 3), (20, 2), (40, 1), (60, 0)]
    limited = solve(p | {"max_points": 2})
    assert (
        not limited.complete
        and limited.status == "FEASIBLE"
        and limited.solutions == r.solutions[:2]
    )
    lex = p | {"mode": "lexicographic"}
    assert solve(lex).solutions[0].metrics["shipping_cost"] == 0
    assert (
        solve(lex | {"objectives": ["shortage_units", "shipping_cost"]})
        .solutions[0]
        .metrics["shipping_cost"]
        == 60
    )
    capped = solve(
        p
        | {
            "constraints": [
                {"type": "metric_limit", "id": "money", "metric": "shipping_cost", "maximum": 20}
            ]
        }
    )
    assert capped.complete and len(capped.solutions) == 2


def test_timeout(monkeypatch):
    original = advanced._search
    calls = 0

    def stop(*args):
        nonlocal calls
        calls += 1
        if calls == 1:
            return original(*args)
        return None, advanced.cp.UNKNOWN

    monkeypatch.setattr(advanced, "_search", stop)
    p = data("pareto")
    result = solve(p | {"mode": "lexicographic"})
    assert result.status == "FEASIBLE" and not result.complete
    assert [t.status for t in result.solutions[0].tiers] == ["OPTIMAL", "UNKNOWN"]
    calls = 0
    r = solve(p)
    assert r.status == "UNKNOWN" and not r.solutions
    monkeypatch.setattr(advanced, "_search", original)
    assert solve(p, time_limit_seconds=1e-10).status == "UNKNOWN"


def test_repairs():
    p = data("repair")
    p["constraints"].append(
        {"id": "redundant", "type": "metric_limit", "metric": "shipping_cost", "maximum": 90}
    )
    r = solve(p)
    assert r.status == "INFEASIBLE" and r.solutions == ()
    assert r.conflict.irreducible and r.conflict.rule_ids == ("budget", "service")
    assert r.repair_status == "OPTIMAL"
    assert r.repair.metrics["relaxation_cost"] == 40 and r.repair.increases == {"budget": 40}
    assert solve(p | {"propose_relaxation": False}).repair is None
    p["constraints"][0].pop("relaxation")
    assert solve(p).repair.increases == {"service": 2}
    p["constraints"][1]["relaxation"]["max_increase"] = 1
    r = solve(p)
    assert r.repair_status == "INFEASIBLE" and r.repair is None
    p["problem"]["demands"][0].pop("shortage_penalty_minor")
    p["problem"]["supplies"][0]["units"] = 0
    assert solve(p).conflict.base_infeasible


@pytest.mark.parametrize(
    "update",
    [
        {"objectives": ["typo"]},
        {"objectives": []},
        {"objectives": ["total_cost", "total_cost"]},
        {"mode": "pareto", "objectives": ["shipping_cost"]},
        {"propose_relaxation": True},
        {"constraints": [{"type": "unknown", "id": "x"}]},
        {
            "constraints": [
                {
                    "type": "material",
                    "id": "x",
                    "initial": 1,
                    "usage": [{"operation": "A", "units": 1}],
                }
            ]
        },
        {"mode": "lexicographic", "max_points": 1},
        {"schema_version": "1.0"},
    ],
)
def test_policy_validation(update):
    with pytest.raises(ValidationError):
        solve(data("pareto") | update)


def test_cli(monkeypatch, capsys):
    for example, exit_code in (("repair", 3), ("pareto", 0), ("resources", 0)):
        monkeypatch.setattr(
            sys, "argv", ["bdoptimizer", str(examples / "advanced" / (example + ".json"))]
        )
        assert main() == exit_code
        assert json.loads(capsys.readouterr().out)["schema_version"] == "1.1"
    with pytest.raises(ValueError, match="cp_sat"):
        solve(data("pareto"), solver="highs")


@settings(max_examples=40, derandomize=True, deadline=None)
@given(
    st.integers(0, 6), st.integers(0, 5), st.integers(0, 5), st.integers(0, 3), st.integers(0, 3)
)
def test_pareto_enumeration(quantity, c1, c2, b1, b2):
    p = data("pareto")
    problem = p["problem"]
    problem["supplies"][0]["units"] = quantity
    problem["demands"][0]["units"] = quantity
    problem["lanes"] = [
        problem["lanes"][0] | {"id": name, "unit_cost_minor": c, "capacity": cap}
        for name, c, cap in (("x", c1, b1), ("y", c2, b2))
    ]
    possible = {
        (i * c1 + j * c2, quantity - i - j)
        for i, j in product(range(b1 + 1), range(b2 + 1))
        if i + j <= quantity
    }
    expected = sorted(
        (x, y)
        for x, y in possible
        if not any(u <= x and v <= y and (u, v) != (x, y) for u, v in possible)
    )
    r = solve(p)
    assert r.complete and r.status == "OPTIMAL"
    assert [
        (s.metrics["shipping_cost"], s.metrics["shortage_units"]) for s in r.solutions
    ] == expected


@settings(max_examples=35, derandomize=True, deadline=None)
@given(st.integers(1, 70), st.integers(1, 70), st.integers(1, 40), st.integers(1, 3))
def test_repair_enumeration(w1, w2, b1, b2):
    p = data("repair")
    for rule, w, b in zip(p["constraints"], [w1, w2], [b1, b2], strict=True):
        rule["relaxation"] = {"cost_per_unit": w, "max_increase": b}
    feasible = [
        max(0, 20 * q - 20) * w1 + (3 - q) * w2
        for q in range(4)
        if 20 * q - 20 <= b1 and 3 - q <= b2
    ]
    r = solve(p)
    if feasible:
        assert r.repair.metrics["relaxation_cost"] == min(feasible)
    else:
        assert r.repair_status == "INFEASIBLE" and r.repair is None
