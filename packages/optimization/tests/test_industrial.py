import json
from copy import deepcopy
from pathlib import Path
from random import Random

import pytest
from pydantic import TypeAdapter

from bdoptimizer import Industrial, IndustrialResult, OptimizationEngine, certify
from bdoptimizer.certification import ORACLES, Counter
from bdoptimizer.models_v13 import PLANS

ROOT = Path(__file__).parents[1]
API = TypeAdapter(Industrial)
FILES = ROOT / "examples" / "v04"
NAMES = [f.stem for f in FILES.glob("*.json")]


def case(name):
    return json.loads((FILES / f"{name}.json").read_text())


def solve(data, verify=True, **opts):
    p = API.validate_python(data)
    r = OptimizationEngine().solve(p, **opts)
    if verify and r.checked:
        report = certify(p, r)
        assert report.optimality == "verified"
    return r


@pytest.mark.parametrize("name", NAMES)
def test_certified_examples_and_contract(name):
    p = OptimizationEngine.load(FILES / f"{name}.json")
    folder = ROOT / "contracts" / "1.3"
    assert API.validate_json((folder / f"{name}.request.json").read_bytes()) == p
    r = IndustrialResult.model_validate_json((folder / f"{name}.response.json").read_bytes())
    assert certify(p, r).model_dump(mode="json") == json.loads(
        (folder / f"{name}.certificate.json").read_text()
    )
    assert certify(p, r, 1).optimality == "unverified"
    assert solve(case(name)).objective_value == r.objective_value
    with pytest.raises(ArithmeticError):
        certify(p, r.model_copy(update={"objective_value": r.objective_value + 1}))
    with pytest.raises(ArithmeticError):
        certify(p, r.model_copy(update={"input_sha256": "unknown"}))


@pytest.mark.parametrize("name", NAMES)
def test_exhausted_budget_and_unknown_options(name):
    d = case(name)
    r = solve(d, time_limit_seconds=1e-9)
    assert r.status == "UNKNOWN" and not r.checked and r.plan is None
    with pytest.raises(ValueError):
        solve(d, solver="cp_sat")
    with pytest.raises(ValueError):
        solve({**d, "typo": True})


@pytest.mark.parametrize("name", NAMES)
def test_reject_corrupt_plan(name):
    req = API.validate_python(case(name))
    r = OptimizationEngine().solve(req)
    plan = deepcopy(r.plan)
    if name == "traffic":
        plan["tours"][0]["visits"].reverse()
    elif name == "stock":
        plan["shipments"]["line"]["oil"][0] = 5
    elif name == "schedule":
        plan["assignments"].pop()
    elif name == "roster":
        plan["shifts"].pop()
    else:
        plan["costs"]["ordinary"] += 1
    with pytest.raises(ArithmeticError):
        req.audit(PLANS[req.task].model_validate(plan))


def test_stock_shared_freight_and_storage():
    d = case("stock")
    r = solve(d)
    assert r.objective_value == 17
    assert r.plan["closing"]["shop"]["oil"][1] == 1
    d["links"][0]["capacity"] = 3
    assert solve(d).status == "INFEASIBLE"
    d = case("stock")
    d["nodes"][1]["capacity"] = 4
    assert solve(d).status == "INFEASIBLE"
    d = case("stock")
    d["nodes"][0]["items"][0]["lead"] = 1
    assert solve(d).status == "INFEASIBLE"
    d["nodes"][0]["items"][0]["initial"] = 1
    assert solve(d).checked


def test_storage_safety_and_dead_horizon():
    d = case("stock")
    d["nodes"][1]["items"][1]["safety"] = 1
    assert solve(d).status == "INFEASIBLE"
    d["nodes"][1]["items"][1]["initial"] = 1
    assert solve(d).checked
    d["nodes"][1]["items"].pop()
    with pytest.raises(ValueError):
        solve(d)


def test_two_trips_are_necessary():
    d = case("traffic")
    r = solve(d)
    assert r.objective_value == 31 and len(r.plan["tours"]) == 2
    d["vehicles"][0]["trips"] = 1
    assert solve(d).status == "INFEASIBLE"
    d["vehicles"][0].update(trips=2, turnaround=30)
    assert solve(d).status == "INFEASIBLE"


def test_wait_across_traffic_boundary_and_zero_time_arcs():
    d = case("traffic")
    d["requests"] = d["requests"][:1]
    d["traffic"] = [
        {"start": 0, "minutes": [[0, 7, 1], [1, 0, 4], [3, 1, 0]]},
        {"start": 5, "minutes": [[0] * 3 for _ in range(3)]},
    ]
    r = solve(d)
    assert r.objective_value == 5 and r.plan["tours"][0]["depart"] >= 5
    d["requests"][0]["eligible"] = []
    assert solve(d).status == "INFEASIBLE"
    d["traffic"][1]["start"] = 0
    with pytest.raises(ValueError):
        solve(d)


def test_vehicle_capacity_and_eligibility():
    d = case("traffic")
    d["vehicles"].append({**d["vehicles"][0], "id": "X", "capacity": 2})
    d["requests"][0]["eligible"] = ["X"]
    assert solve(d).status == "INFEASIBLE"
    d["vehicles"][1]["capacity"] = 3
    assert solve(d).checked


def test_consecutive_days_and_rest():
    d = case("roster")
    d["people"] = d["people"][:2]
    d["policy"]["max_consecutive"] = 1
    assert solve(d).status == "INFEASIBLE"
    d["policy"].update(max_consecutive=2, rest=1440)
    assert solve(d).status == "INFEASIBLE"
    d["policy"].update(rest=0, rolling_minutes=479)
    assert solve(d).status == "INFEASIBLE"
    d["policy"]["rolling_minutes"] = 480
    assert solve(d).checked


def test_overnight_minutes_and_break_requirements():
    d = case("roster")
    d["people"] = d["people"][:1]
    d["policy"].update(rolling_days=1, rolling_minutes=240)
    d["templates"] = [
        {"id": "night", "starts": [1200], "duration": 480, "pause": 30, "break_offsets": [240]}
    ]
    d["requirements"] = [
        {"start": 1200, "end": 1440, "skill": "sales", "count": 1},
        {"start": 1470, "end": 1680, "skill": "sales", "count": 1},
    ]
    r = solve(d)
    assert r.objective_value == 450
    d["locked"] = r.plan["shifts"]
    d["people"][0].update(regular=400, avoid={"night": 5})
    assert solve(d).objective_value == 555
    d["requirements"][0]["end"] = 1441
    assert solve(d).status == "INFEASIBLE"
    d["requirements"][0]["end"] = 1440
    d["policy"]["break_minutes"] = 45
    assert solve(d).status == "INFEASIBLE"


def test_multiskill_employee_cannot_cover_two_roles():
    d = case("roster")
    d["people"] = d["people"][:1]
    d["people"][0]["skills"].append("cash")
    d["requirements"] = [
        {"start": 550, "end": 700, "skill": s, "count": 1} for s in ("sales", "cash")
    ]
    assert solve(d).status == "INFEASIBLE"


def test_expected_and_robust_select_different_commitments():
    expected = solve(case("expected"))
    robust = solve(case("robust"))
    assert expected.objective_value / expected.evidence["denominator"] == 24.8
    assert robust.objective_value == 42
    assert expected.plan["orders"] != robust.plan["orders"]
    assert robust.evidence["cuts"] > 0


def test_randomized_scenario_oracle():
    rng = Random(20)
    for _ in range(20):
        d = case("expected")
        d["budget"] = rng.randrange(26)
        for item in d["items"]:
            item.update(
                limit=rng.randint(1, 6),
                price=rng.randrange(6),
                excess=rng.randrange(6),
                rush=rng.randrange(8),
            )
        for criterion in ("expected", "worst_case"):
            d["criterion"] = criterion
            r = solve(d)
            direct = solve({**d, "method": "direct"})
            assert r.status == direct.status == "OPTIMAL"
            assert r.objective_value == direct.objective_value


def test_random_tiny_routes_against_enumeration():
    rng = Random(3)
    for _ in range(16):
        d = case("traffic")
        for band in d["traffic"]:
            band["minutes"] = [
                [rng.randrange(10) if i != j else 0 for i in range(5)] for j in range(5)
            ]
        p = API.validate_python(d)
        exact = min(ORACLES[p.task](p, Counter(10000)), default=None)
        r = solve(d)
        assert r.objective_value == exact
        assert r.status == ("OPTIMAL" if exact is not None else "INFEASIBLE")


def test_schema_links_and_cli(monkeypatch, capsys):
    from bdoptimizer.__main__ import main

    folder = ROOT / "contracts" / "1.3"

    def check(data, root):
        if isinstance(data, dict):
            if "$ref" in data:
                assert data["$ref"].startswith("#/$defs/")
                assert data["$ref"].split("/")[-1] in root["$defs"]
            for node in data.values():
                check(node, root)
        if isinstance(data, list):
            for node in data:
                check(node, root)

    for f in folder.glob("*.schema.json"):
        body = json.loads(f.read_text())
        check(body, body)
    monkeypatch.setattr(
        "sys.argv",
        [
            "bdoptimizer",
            str(FILES / "traffic.json"),
            "--verify",
            str(folder / "traffic.response.json"),
        ],
    )
    assert main() == 0 and json.loads(capsys.readouterr().out)["optimality"] == "verified"
    monkeypatch.setattr(
        "sys.argv",
        [
            "bdoptimizer",
            str(FILES / "traffic.json"),
            "--verify",
            str(folder / "stock.response.json"),
        ],
    )
    assert main() == 4 and json.loads(capsys.readouterr().out)["status"] == "VALIDATION_FAILED"


def test_corrupt_denominator():
    p = API.validate_python(case("expected"))
    r = OptimizationEngine().solve(p)
    r.evidence["denominator"] = 100
    with pytest.raises(ArithmeticError):
        certify(p, r)


def test_validation_failure_does_not_leak_a_plan(monkeypatch):
    p = API.validate_python(case("traffic"))
    monkeypatch.setattr(type(p), "audit", lambda self, x: 999)
    r = OptimizationEngine().solve(p)
    assert r.status == "VALIDATION_FAILED" and r.plan is None and not r.checked
