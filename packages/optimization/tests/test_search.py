import json
from pathlib import Path

import pytest

from bdoptimizer import OptimizationEngine, Search, StaffedPlan, verify_search

ROOT = Path(__file__).parents[1] / "examples" / "v03"


def case(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def run(d, **options):
    p = Search.model_validate(d)
    result = OptimizationEngine().solve(p, **options)
    if result.checked:
        assert verify_search(p, StaffedPlan.model_validate(result.plan)) == (
            result.objective_value,
            result.evidence["changes"],
        )
    return result


@pytest.mark.parametrize("method", ["exact", "lns", "alns", "rolling"])
def test_joint_move_beats_dispatch(method):
    d = case("rolling" if method == "rolling" else "alns")
    d.update(method=method, neighborhood=2)
    r = run(d)
    assert r.evidence["initial_score"] == (5, 0)
    assert r.objective_value == 3 and r.checked
    moves = {
        "exact": ["global"],
        "lns": ["random"],
        "alns": ["random", "machine", "late", "nearby"],
        "rolling": ["rolling"],
    }
    assert r.evidence["trace"][0]["move"] in moves[method]


def test_adaptive_widening_and_local_proof():
    d = case("alns")
    local = run({**d, "iterations": 3})
    assert local.status == "FEASIBLE" and local.objective_value == 5
    assert local.best_bound < 5 and all(t["restricted"] for t in local.evidence["trace"])
    r = run(d)
    assert r.status == "OPTIMAL" and r.objective_value == 3
    assert any(v != 1 for v in r.evidence["operator_weights"].values())
    assert r.evidence["trace"] == run(d).evidence["trace"]


def test_global_tuning_and_small_budget():
    d = case("alns")
    r = run({**d, "profile": "auto"})
    assert r.evidence["trace"][0]["move"] == "tune" and r.status == "OPTIMAL"
    r = run(d, time_limit_seconds=1e-9)
    assert r.status == "FEASIBLE" and not r.evidence["trace"]
    assert run(case("crew"), time_limit_seconds=1e-9).status == "UNKNOWN"


def test_recover_mid_operation_and_blocked_history():
    d = case("recovery")
    r = run(d)
    assert r.status == "OPTIMAL" and r.evidence["changes"] == 1
    a, b = r.plan["schedule"]["assignments"]
    assert (a["machine"], a["start"]) == ("N", 1)
    assert b == d["previous"]["schedule"]["assignments"][0]
    d["problem"]["machines"][0]["outages"][0]["start"] = 2
    assert run(d).status == "INFEASIBLE"


def test_tie_break_keeps_future_work():
    d = case("recovery")
    d["now"] = 0
    d["previous"] = run(d).plan
    assert run(d).evidence["changes"] == 0


def test_roster_includes_cleaning_and_respects_history():
    d = case("crew")
    r = run(d)
    assert r.status == "OPTIMAL"
    duty = next(t for t in r.plan["duties"] if t["kind"] == "setup")
    assert duty["employee"] == "Sam" and duty["end"] - duty["start"] == 4
    repaired = run({**d, "previous": r.plan, "now": duty["start"] + 1})
    assert repaired.checked and duty in repaired.plan["duties"]
    duty["employee"] = "Lee"
    with pytest.raises(ArithmeticError):
        verify_search(Search.model_validate(d), StaffedPlan.model_validate(r.plan))


@pytest.mark.parametrize(
    "field,value",
    [
        ("skills", ["operator"]),
        ("max_minutes", 3),
        ("rest", 60),
        ("shifts", [{"start": 0, "end": 3}]),
    ],
)
def test_infeasible_staffing(field, value):
    d = case("crew")
    d["employees"] = d["employees"][:1]
    d["employees"][0][field] = value
    assert run(d).status == "INFEASIBLE"


def test_rolling_does_not_backdate_or_reopen():
    d = case("rolling")
    d.update(window=1, lookahead=0)
    r = run(d)
    assert r.objective_value == 5
    assert len(r.evidence["trace"]) == 2
    assert all(t["restricted"] for t in r.evidence["trace"])


def test_multiple_workers_per_skill():
    d = case("crew")
    d["needs"][0]["count"] = 2
    r = run(d)
    assert r.checked
    assert len({x["employee"] for x in r.plan["duties"] if x["target"] == "A"}) == 2
    d["needs"][0]["count"] = 3
    assert run(d).status == "INFEASIBLE"


def test_staffed_dispatch_reserves_material_and_audits_coverage():
    from benchmarks.qualify import cases

    name, req = list(cases())[-1]
    assert name == "staffed100"
    result = run(req.model_dump(), time_limit_seconds=2)
    assert result.checked and result.evidence["initial_score"] is not None
    assert len(result.plan["duties"]) == 100
    assert sum(a["start"] < 110 for a in result.plan["schedule"]["assignments"]) <= 20
