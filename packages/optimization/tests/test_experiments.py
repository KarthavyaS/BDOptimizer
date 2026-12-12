import json
from itertools import product
from pathlib import Path
from random import Random

import pytest
from pydantic import TypeAdapter

from bdoptimizer import Experiment, Facility, OptimizationEngine
from benchmarks.qualify import TARGETS, facilities

ROOT = Path(__file__).parents[1] / "examples" / "v03"
adapter = TypeAdapter(Experiment)


def case(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def solve(d, **kwargs):
    return OptimizationEngine().solve(adapter.validate_python(d), **kwargs)


def test_three_objective_frontier():
    d = case("frontier")
    r = solve(d)
    assert r.status == "OPTIMAL" and r.evidence["complete"]
    assert [
        tuple(p["metrics"][k] for k in d["policy"]["objectives"]) for p in r.plan["points"]
    ] == [(20 * i, 3 - i, 300 - 80 * i) for i in range(4)]
    partial = solve({**d, "max_points": 2})
    assert len(partial.plan["points"]) == 2 and partial.status == "FEASIBLE"
    assert not partial.evidence["complete"]


def test_sensitivity_without_mutation():
    d = case("sensitivity")
    r = solve(d)
    assert r.checked and [row["delta"] for row in r.plan["scenarios"]] == [None, 80, 240]
    assert d["problem"]["supplies"][0]["units"] == 3
    for path in (["supplies", 12, "units"], ["currency"], ["currency", 0], ["__class__"]):
        d["changes"][0]["path"] = path
        with pytest.raises(ValueError):
            solve(d)


def test_fleet_legs_eligibility_and_pairs():
    d = case("fleet")
    r = solve(d)
    assert r.status == "OPTIMAL" and r.objective_value == 43
    assert r.plan["routes"][1]["returned"] == 15
    d["pairs"] = [["B", "A"]]
    assert solve(d).status == "INFEASIBLE"
    d["pairs"] = []
    d["depots"][0]["eligible"] = []
    assert solve(d).status == "INFEASIBLE"


def test_precedence_with_zero_times():
    d = case("fleet")
    d["depots"] = []
    d["problem"]["travel_minutes"] = [[0] * 4 for _ in range(4)]
    for stop in d["problem"]["stops"]:
        stop.update(earliest=0, latest=1, service=0)
    d["pairs"] = [["B", "A"]]
    r = solve(d)
    assert r.objective_value == 0
    assert [v["stop"] for v in r.plan["routes"][0]["visits"]] == ["B", "A"]


@pytest.mark.parametrize("method", ["cp_sat", "highs", "hybrid"])
def test_lead_time_and_emergency(method):
    d = case("network")
    d["method"] = method
    r = solve(d)
    assert r.status == "OPTIMAL" and r.objective_value == 25
    assert r.plan["transfers"]["truck"] == [4, 4, 0]
    assert len(r.evidence["trace"]) == (2 if method == "hybrid" else 1)
    d["nodes"][1]["demand"][0] = 2
    assert solve(d).objective_value == 45
    del d["nodes"][1]["emergency_price"]
    assert solve(d).status == "INFEASIBLE"


def test_tiny_warehouse_exhaustive_oracle():
    rng = Random(42)
    for _ in range(20):
        supplies = [(rng.randint(1, 5), rng.randrange(8)) for _ in range(2)]
        clients = [(rng.randint(1, 4), rng.randrange(8), rng.randrange(8)) for _ in range(2)]
        costs = []
        for x, y in product(range(clients[0][0] + 1), range(clients[1][0] + 1)):
            a, b = clients[0][0] - x, clients[1][0] - y
            if x + y <= supplies[0][0] and a + b <= supplies[1][0]:
                costs.append(
                    (supplies[0][1] if x + y else 0)
                    + (supplies[1][1] if a + b else 0)
                    + x * clients[0][1]
                    + y * clients[1][1]
                    + a * clients[0][2]
                    + b * clients[1][2]
                )
        for method in ("benders", "milp"):
            p = Facility(
                schema_version="1.2",
                task="facility",
                method=method,
                supplies=supplies,
                clients=clients,
            )
            r = OptimizationEngine().solve(p)
            assert r.status == ("OPTIMAL" if costs else "INFEASIBLE")
            assert r.objective_value == min(costs, default=None)


WAREHOUSES = list(facilities())


def test_transport_matrix_complete():
    assert sorted((name, p.method) for name, p in WAREHOUSES) == [
        (name, method) for name in ("cap41", "cap61", "cap74") for method in ("benders", "milp")
    ]


@pytest.mark.parametrize("name,p", WAREHOUSES, ids=[f"{name}-{p.method}" for name, p in WAREHOUSES])
def test_published_transport_cost(name, p):
    # Reconstruct costs from raw decisions without using the engine's checker.
    r = OptimizationEngine().solve(p, time_limit_seconds=60)
    assert r.status == "OPTIMAL" and r.checked and r.plan is not None
    opened, flows = r.plan["opened"], r.plan["flows"]
    assert len(opened) == len(flows) == len(p.supplies)
    total = 0
    for i, (capacity, fee) in enumerate(p.supplies):
        assert type(opened[i]) is int and opened[i] in (0, 1)
        assert len(flows[i]) == len(p.clients)
        assert all(type(q) is int and q >= 0 for q in flows[i])
        assert sum(flows[i]) <= capacity * opened[i]
        total += fee * opened[i]
    for j, (demand, *prices) in enumerate(p.clients):
        assert sum(row[j] for row in flows) == demand
        total += sum(row[j] * price for row, price in zip(flows, prices, strict=True))
    assert total == TARGETS[name] == r.objective_value == r.best_bound


@pytest.mark.parametrize("name", ["network", "facility", "fleet", "frontier", "sensitivity"])
def test_timeout_and_strict_options(name):
    d = case(name)
    r = solve(d, time_limit_seconds=1e-9)
    assert r.status == "UNKNOWN" and r.plan is None and not r.checked
    with pytest.raises(ValueError):
        solve(d, solver="highs")
    with pytest.raises(ValueError):
        solve({**d, "typo": 1})
