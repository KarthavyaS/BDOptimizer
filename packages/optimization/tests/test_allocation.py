from itertools import product
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from bdoptimizer import Allocation, OptimizationEngine, Plan, check_allocation, solvers
from bdoptimizer.core import integral

engine = OptimizationEngine()
directory = Path(__file__).parents[1] / "examples"
base = engine.load(directory / "allocation.json")
both = pytest.mark.parametrize("backend", ["highs", "cp_sat"])


def changed(**fields):
    return Allocation.model_validate(base.model_dump() | fields)


@both
def test_known_optimum(backend):
    result = engine.solve(base, solver=backend)
    assert result.status == "OPTIMAL"
    assert result.objective_value == result.best_bound == 2000
    assert result.baseline_objective == 5500
    assert result.baseline_improvement_percent == pytest.approx(100 * 35 / 55)
    assert result.optimality_gap == 0
    assert result.validation_report.passed
    assert {move.lane: move.units for move in result.plan.shipments} == {"W1-B": 5, "W2-A": 5}


@both
def test_mixed_products(backend):
    p = engine.load(directory / "capacity.json")
    r = engine.solve(p, solver=backend)
    assert r.status == "OPTIMAL"
    assert r.objective_value == 2100
    assert r.plan.shortages[0].units == 1
    assert r.plan.shortages[0].demand == "Y"
    assert check_allocation(p, r.plan).passed


@both
def test_greedy_failure_does_not_mean_infeasible(backend):
    p = changed(lanes=base.lanes[:3])
    r = engine.solve(p, solver=backend)
    assert r.baseline_objective is None
    assert r.status == "OPTIMAL" and r.objective_value == 2000


@both
def test_budget_conflict(backend):
    # Each store has individually cheap lanes but they compete for W1.
    r = engine.solve(changed(budget_minor=1999), solver=backend)
    assert r.status == "INFEASIBLE"
    assert r.plan is None and r.objective_value is None


@both
def test_prechecks_and_empty_problem(backend):
    r = engine.solve(changed(lanes=[]), solver=backend)
    assert r.status == "INFEASIBLE" and "incoming" in r.reason
    assert "budget" in engine.solve(changed(budget_minor=1), solver=backend).reason
    p = changed(supplies=[x.model_copy(update={"units": 0}) for x in base.supplies])
    assert "stock shortfall" in engine.solve(p, solver=backend).reason
    p = changed(demands=[x.model_copy(update={"units": 0}) for x in base.demands])
    r = engine.solve(p, solver=backend)
    assert r.objective_value == 0 and r.optimality_gap == 0
    assert r.baseline_improvement_percent is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("source", "missing"),
        ("demand", "missing"),
        ("pool", "missing"),
        ("unit_cost_minor", -1),
        ("capacity", True),
        ("capacity", "5"),
        ("capacity", 0.1),
        ("load_per_unit", 2),
        ("unknown", True),
        ("id", "W1-B"),
        ("id", "  "),
    ],
)
def test_invalid_lanes(field, value):
    with pytest.raises(ValidationError):
        changed(lanes=[base.lanes[0].model_dump() | {field: value}, *base.lanes[1:]])


def test_contract(tmp_path):
    with pytest.raises(ValidationError):
        changed(demands=[x.model_dump() | {"product": "other"} for x in base.demands])
    with pytest.raises(ValidationError):
        changed(extra_rule=True)
    with pytest.raises(ValidationError):
        changed(schema_version="4")
    with pytest.raises(ValidationError):
        engine.solve(base, time_limit_seconds=0)
    with pytest.raises(ValidationError):
        changed(
            supplies=[x.model_dump() | {"units": 10**9} for x in base.supplies],
            demands=[x.model_dump() | {"units": 10**9} for x in base.demands],
            lanes=[x.model_dump() | {"unit_cost_minor": 10**9} for x in base.lanes],
        )
    f = tmp_path / "bad.json"
    f.write_text('{"x":1,"x":2}')
    with pytest.raises(ValueError, match="Duplicate"):
        engine.load(f)


def test_bad_plan():
    p = engine.load(directory / "capacity.json")
    plan = Plan.model_validate(
        {
            "shipments": [{"lane": s, "units": 5} for s in ("A-X", "A-X", "bad", "courier")],
            "shortages": [{"demand": s, "units": 1} for s in ("X", "X", "missing")],
        }
    )
    errors = " ".join(check_allocation(p, plan, 0).errors)
    for label in (
        "Duplicate shipment",
        "Unknown lane",
        "Insufficient stock",
        "Pool capacity",
        "Lane capacity",
        "Mandatory demand",
        "Demand balance",
        "Duplicate shortage",
        "Unknown demand",
        "budget",
        "objective",
    ):
        assert label in errors


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        (solvers.Outcome("UNKNOWN", "limit"), "UNKNOWN"),
        (solvers.Outcome("INFEASIBLE", "contradiction"), "VALIDATION_FAILED"),
        (solvers.Outcome("OPTIMAL", "bad cost", (0, 5, 5, 0), 500, 500), "VALIDATION_FAILED"),
        (solvers.Outcome("OPTIMAL", "bad bound", (0, 5, 5, 0), 2000, 1900), "VALIDATION_FAILED"),
        (solvers.Outcome("OPTIMAL", "bad length", (0,), 0, 0), "VALIDATION_FAILED"),
        (solvers.Outcome("FEASIBLE", "bad units", (0, 6, 5, 0), 2200, 100), "VALIDATION_FAILED"),
        (solvers.Outcome("FEASIBLE", "bad balance", (0, 4, 5, 0), 1800, 100), "VALIDATION_FAILED"),
        (solvers.Outcome("FEASIBLE", "limit", (0, 5, 5, 0), 2000, 1800), "FEASIBLE"),
    ],
)
def test_solver_boundary(monkeypatch, raw, status):
    monkeypatch.setitem(solvers.ADAPTERS, "highs", lambda *_: raw)
    r = engine.solve(base)
    assert r.status == status
    if status == "FEASIBLE":
        assert r.optimality_gap == 0.1
    else:
        assert r.plan is None and r.objective_value is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), 0.5])
def test_fractional_decisions_rejected(bad):
    with pytest.raises(ArithmeticError):
        integral(bad)


@settings(max_examples=100, deadline=None, derandomize=True)
@given(
    st.lists(st.integers(0, 3), min_size=8, max_size=8),
    st.lists(st.integers(0, 9), min_size=4, max_size=4),
    st.one_of(st.none(), st.integers(0, 12)),
    st.integers(0, 60),
)
def test_against_exhaustive_oracle(bounds, costs, penalty, budget):
    s, t, u, v, *caps = bounds
    p = changed(
        supplies=[
            x.model_dump() | {"units": q} for x, q in zip(base.supplies, (s, t), strict=True)
        ],
        demands=[
            base.demands[0].model_dump() | {"units": u},
            base.demands[1].model_dump() | {"units": v, "shortage_penalty_minor": penalty},
        ],
        lanes=[
            x.model_dump() | {"capacity": cap, "unit_cost_minor": price}
            for x, cap, price in zip(base.lanes, caps, costs, strict=True)
        ],
        budget_minor=budget,
    )
    feasible = []
    for a, b, c, d in product(*(range(k + 1) for k in caps)):
        if a + b > s or c + d > t or a + c != u or b + d > v or (penalty is None and b + d != v):
            continue
        cost = a * costs[0] + b * costs[1] + c * costs[2] + d * costs[3]
        if cost <= budget:
            feasible.append(cost + (v - b - d) * (penalty or 0))
    for solver in ("highs", "cp_sat"):
        result = engine.solve(p, solver=solver)
        assert result.status == ("OPTIMAL" if feasible else "INFEASIBLE"), result
        assert result.objective_value == min(feasible, default=None)
