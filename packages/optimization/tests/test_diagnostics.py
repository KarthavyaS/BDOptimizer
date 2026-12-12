import json
from pathlib import Path

import pytest

from bdoptimizer import OBJECTIVES, OptimizationEngine, PlanningSpec, advanced
from bdoptimizer.advanced_models import build_problem
from bdoptimizer.core import Options

root = Path(__file__).parents[1] / "examples"
engine = OptimizationEngine()


@pytest.mark.parametrize("name", ["allocation", "inventory", "routing", "scheduling"])
def test_base_diagnosis(name):
    p = json.loads((root / f"{name}.json").read_text())
    if name == "allocation":
        p["budget_minor"] = 1999
    if name == "inventory":
        p["items"][0]["initial"] = 0
    if name == "routing":
        p["vehicles"][0]["capacity"] = 1
    if name == "scheduling":
        p["jobs"][0]["deadline"] = 30
    spec = PlanningSpec.model_validate(
        {"schema_version": "1.1", "problem": p, "objectives": [next(iter(OBJECTIVES[name]))]}
    )
    r = engine.solve(spec)
    assert r.status == "INFEASIBLE" and not r.solutions
    conflict = r.conflict
    assert conflict.base_infeasible and not conflict.rule_ids
    if name == "allocation":
        assert "budget" in conflict.base_rows
    elif name == "inventory":
        assert any("balance" in s for s in conflict.base_rows)
    else:
        assert conflict.details


def test_interrupted_explanation():
    spec = engine.load(root / "advanced/repair.json")
    c = advanced.diagnose(spec, Options(solver="cp_sat"), 0)
    assert not c.irreducible and set(c.rule_ids) == {"service", "budget"}


def test_bad_measurement(monkeypatch):
    spec = engine.load(root / "advanced/resources.json")
    real = advanced.measure

    def corrupted(*args):
        metrics, setups, excess = real(*args)
        metrics["makespan"] += 1
        return metrics, setups, excess

    monkeypatch.setattr(advanced, "measure", corrupted)
    r = engine.solve(spec)
    assert r.status == "VALIDATION_FAILED" and not r.solutions


def test_proven_priority_only(monkeypatch):
    p = engine.load(root / "advanced/resources.json")
    real = advanced._search
    calls = []

    def limited(*args):
        solver, status = real(*args)
        calls.append(status)
        return solver, advanced.cp.FEASIBLE

    monkeypatch.setattr(advanced, "_search", limited)
    r = engine.solve(p)
    assert len(calls) == 1 and r.status == "FEASIBLE" and not r.complete
    assert r.solutions[0].tiers[0].status == "FEASIBLE"


def test_zero_cost_and_no_stock():
    p = json.loads((root / "advanced/pareto.json").read_text())
    p["problem"]["demands"][0]["units"] = 0
    spec = PlanningSpec.model_validate(p)
    assert not build_problem(spec).decisions
    r = engine.solve(spec)
    assert r.complete and r.solutions[0].metrics["total_cost"] == 0
