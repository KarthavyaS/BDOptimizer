import json
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from math import prod
from pathlib import Path
from random import Random

import pytest

from bdoptimizer import (
    DecomposedResult,
    DecomposedSchedule,
    OptimizationEngine,
    RouteSearch,
    Selector,
    SolvePool,
    verify_decomposition,
)
from bdoptimizer.industrial import digest
from bdoptimizer.lagrangian import ChainProof
from bdoptimizer.machine_prices import MachineProof, replay_machine
from bdoptimizer.time_lp import domains, evaluate
from bdoptimizer.worker import enqueue, fit, run_one
from benchmarks.asu import cases, replay, request, shifted
from benchmarks.quality import large_delivery

ROOT = Path(__file__).parents[1]
ENGINE = OptimizationEngine()
REPORT = json.loads((ROOT / "benchmarks" / "asu-results.json").read_text())


@pytest.mark.parametrize("case", cases(), ids=lambda item: item["name"])
def test_asu_replay_all(case):
    (row,) = [r for r in REPORT["runs"] if r["name"] == case["name"]]
    assert row["seed"] == 1 and row["seconds"] == 300
    assert row["input"] == digest(request(case))
    assert replay(case, row["routes"]) == row["cost"] == row["trace"][-1]["cost"]
    assert row["reference"] == case["bks"] <= row["cost"]
    assert row["gap_percent"] == pytest.approx((row["cost"] / case["bks"] - 1) * 100)
    assert row["proof_gap"] == pytest.approx(1 - row["bound"] / row["cost"])
    assert row["bound"] <= case["bks"]
    assert len(row["routes"]) == row["vehicles"]
    with pytest.raises(ValueError, match="coverage"):
        replay(case, row["routes"][:-1])
    with pytest.raises(ValueError, match="capacity"):
        replay(case, [list(range(1, len(case["points"])))])


def test_asu_summary():
    values = [r["gap_percent"] for r in REPORT["runs"]]
    assert len(values) == 7
    assert shifted(values) == pytest.approx(prod(10 + x for x in values) ** (1 / 7) - 10)
    assert shifted(values) == pytest.approx(REPORT["shifted_gap_percent"])


@pytest.mark.parametrize("name,expected", [("schedule", 3), ("delivery", 20)])
def test_contract(name, expected):
    prefix = ROOT / "contracts" / "1.6"
    p = ENGINE.load(prefix / f"{name}.request.json")
    r = DecomposedResult.model_validate_json((prefix / f"{name}.response.json").read_bytes())
    assert verify_decomposition(p, r).model_dump(mode="json") == json.loads(
        (prefix / f"{name}.certificate.json").read_text()
    )
    assert r.objective_value == r.best_bound == expected
    assert ENGINE.solve(p, time_limit_seconds=1e-10).status == "UNKNOWN"
    with pytest.raises(ArithmeticError):
        verify_decomposition(p, r.model_copy(update={"best_bound": 0}))
    if name == "schedule":
        assert r.evidence["time_lp"]["bound"] == 3
        r.evidence["time_lp"]["prices"] = [0]
        with pytest.raises(ArithmeticError):
            verify_decomposition(p, r)


@pytest.mark.parametrize("seed", range(10))
def test_fractional_route_master_and_independent_dp(seed):
    rng = Random(seed)
    q = large_delivery(7, seed).model_dump(mode="json")
    q.update(capacity=3, vehicles=5)
    for s in q["stops"]:
        s.update(x=rng.randrange(-10, 10), y=rng.randrange(-10, 10), demand=1)
    p = RouteSearch.model_validate({"schema_version": "1.6", "task": "route_search", "problem": q})
    r = ENGINE.solve(p, time_limit_seconds=5)
    assert r.status == "OPTIMAL" and r.evidence["complete"]
    assert verify_decomposition(p, r).exact_minimum == r.objective_value
    if seed == 1:
        assert r.evidence["root_bound"] == 60 and r.objective_value == 61
        assert r.evidence["nodes"] >= 3 and r.evidence["branches"] >= 1


@pytest.mark.parametrize("seed", range(10))
def test_machine_prices_and_benders_against_enumeration(seed):
    rng = Random(seed)
    req = ENGINE.load(ROOT / "examples/v07/schedule.json").model_dump(mode="json")
    p = req["problem"]
    p["horizon"] = 12
    p["machines"][0]["outages"] = [{"start": 4, "end": 5}]
    a, b = p["jobs"]
    for j in (a, b):
        j.update(release=rng.randrange(3), weight=rng.randrange(1, 6), due=rng.randrange(6))
    a["operations"].append({"id": "finish", "choices": [{"machine": "N", "duration": 1}]})
    # Enumerate A on M or N, its successor on N, and B on M.
    costs = []
    for t, u, v, length in product(range(12), range(12), range(10), (2, 3)):
        if t < a["release"] or v < b["release"] or u < t + length:
            continue
        busy = [4, v, v + 1, v + 2] + ([t, t + 1] if length == 2 else [])
        if len(busy) != len(set(busy)):
            continue
        costs.append(
            a["weight"] * max(0, u + 1 - a["due"]) + b["weight"] * max(0, v + 3 - b["due"])
        )
    target = min(costs)
    q = DecomposedSchedule.model_validate(req)
    r = ENGINE.solve(q)
    assert r.status == "OPTIMAL" and verify_decomposition(q, r).objective == target
    data = domains(q.problem)
    for _ in range(10):
        time = ChainProof(
            width=rng.randint(1, 4), prices=tuple(rng.randint(0, 5000) for _ in range(4))
        )
        proof = MachineProof(time=time, factors=(rng.randrange(4001), rng.randrange(4001)))
        assert replay_machine(q.problem, proof) <= target
        assert evaluate(data, [rng.randrange(500000) for _ in data[1]]) <= target
    if seed == 0:
        adaptive = q.model_copy(update={"method": "adaptive"})
        result = ENGINE.solve(adaptive)
        assert verify_decomposition(adaptive, result).objective == target
        result.evidence["machine_bound"] += 1
        with pytest.raises(ArithmeticError, match="Machine"):
            verify_decomposition(adaptive, result)


def test_benders_cuts_and_contradictions():
    raw = ENGINE.load(ROOT / "examples/v07/schedule.json").model_dump(mode="json")
    p = raw["problem"]
    p["horizon"] = 300
    p["objective"] = "makespan"
    req = DecomposedSchedule.model_validate(raw)
    r = ENGINE.solve(req)
    assert verify_decomposition(req, r).exact_minimum == 3
    p["horizon"] = 1
    assert ENGINE.solve(DecomposedSchedule.model_validate(raw)).status == "INFEASIBLE"


def test_actual_recombination():
    q = request(cases()[0])
    r = ENGINE.solve(q, time_limit_seconds=1.2, seed=1)
    assert verify_decomposition(q, r).feasibility == "verified"
    assert r.evidence["trace"][0]["columns"] >= 100
    assert (
        replay(cases()[0], [[int(x) for x in path] for path in r.plan["routes"]])
        == r.objective_value
    )


def test_profile_storage_and_atomic_claim(tmp_path):
    case = ROOT / "examples/v07/schedule.json"
    dest = tmp_path / "selector.json"
    fit([case], dest)
    profile = Selector.model_validate_json(dest.read_bytes())
    p = ENGINE.load(case).model_copy(update={"method": "adaptive", "selector": profile})
    key = enqueue(tmp_path, p)
    with SolvePool(workers=1, waiting=0) as pool, ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(lambda _: run_one(tmp_path, pool), range(2)))
    assert results.count(None) == results.count(key) == 1
    r = DecomposedResult.model_validate_json((tmp_path / f"{key}.result.json").read_bytes())
    assert verify_decomposition(p, r).objective == 3
    assert r.evidence["portfolio"]["selector"] == "nearest_neighbors"
    assert (tmp_path / f"{key}.done").exists()
