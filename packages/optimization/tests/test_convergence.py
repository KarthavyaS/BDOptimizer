import json
from itertools import pairwise, permutations, product
from math import hypot
from pathlib import Path
from random import Random

import pytest
from pydantic import ValidationError

from bdoptimizer import (
    ColumnDelivery,
    ConvergenceResult,
    OptimizationEngine,
    Portfolio,
    Selector,
    train_selector,
    verify_convergence,
)
from bdoptimizer.columns import SCALE, RouteProof, distances, replay_routes, walk_minimum
from bdoptimizer.critical import critical_paths
from bdoptimizer.lagrangian import ChainProof, replay_chains
from bdoptimizer.models_v15 import schedule_value
from bdoptimizer.scheduling import Schedule, Scheduling
from benchmarks.convergence import private_cases
from benchmarks.industrial import generate
from benchmarks.quality import large_delivery

ROOT = Path(__file__).parents[1]
OUT = ROOT / "contracts" / "1.5"
ENGINE = OptimizationEngine()


def example(name):
    return ENGINE.load(ROOT / "examples" / "v06" / f"{name}.json")


@pytest.mark.parametrize("name,expected", [("schedule", 3), ("delivery", 20)])
def test_exported_certificates_and_rejection(name, expected):
    p = example(name)
    assert p == ENGINE.load(OUT / f"{name}.request.json")
    saved = ConvergenceResult.model_validate_json((OUT / f"{name}.response.json").read_bytes())
    cert = verify_convergence(p, saved)
    assert cert.exact_minimum == expected and cert.states > 0
    assert cert.model_dump(mode="json") == json.loads(
        (OUT / f"{name}.certificate.json").read_text()
    )
    assert ENGINE.solve(p, time_limit_seconds=1e-10).status == "UNKNOWN"
    with pytest.raises(ValueError):
        ENGINE.solve(p, solver="highs")
    with pytest.raises(ValueError):
        verify_convergence(p, saved, -1)
    with pytest.raises(ArithmeticError):
        verify_convergence(p, saved.model_copy(update={"input_sha256": "fake"}))
    with pytest.raises(ArithmeticError):
        verify_convergence(p, saved.model_copy(update={"best_bound": saved.best_bound + 1}), 0)
    key = "chain_bound" if name == "schedule" else "route_bound"
    saved.evidence[key] += 1
    with pytest.raises(ArithmeticError):
        verify_convergence(p, saved, 0)


@pytest.mark.parametrize("seed", range(12))
def test_chain_duals_against_hand_enumerated_chains(seed):
    # Two jobs. A must precede B. B can use either resource. C competes for M.
    rng = Random(seed)
    r = rng.randrange(3)
    wa, wc = rng.randint(1, 5), rng.randint(1, 5)
    da, dc = rng.randrange(8), rng.randrange(8)

    def op(id, *choices):
        return {"id": id, "choices": [{"machine": m, "duration": d} for m, d in choices]}

    p = Scheduling.model_validate(
        {
            "problem_type": "scheduling",
            "horizon": 11,
            "machines": [{"id": "M", "outages": [{"start": 4, "end": 5}]}, {"id": "N"}],
            "jobs": [
                {
                    "id": "J",
                    "due": da,
                    "release": r,
                    "weight": wa,
                    "return_minutes": 1,
                    "operations": [op("A", ("M", 2)), op("B", ("M", 2), ("N", 3))],
                },
                {"id": "K", "due": dc, "weight": wc, "operations": [op("C", ("M", 2))]},
            ],
        }
    )
    candidates = []
    for a, b, c, on_m in product(range(r, 10), range(10), range(10), (True, False)):
        finish = b + (2 if on_m else 3)
        if b < a + 2 or finish > 11:
            continue
        occupied = [4, a, a + 1, c, c + 1] + ([b, b + 1] if on_m else [])
        if len(occupied) == len(set(occupied)):
            candidates.append(wa * max(0, finish - 1 - da) + wc * max(0, c + 2 - dc))
    optimum = min(candidates)
    for _ in range(20):
        proof = ChainProof(
            width=rng.randint(1, 3), prices=tuple(rng.randrange(6500) for _ in range(6))
        )
        assert replay_chains(p, proof) <= optimum
    q = Portfolio(schema_version="1.5", task="portfolio", problem=p, workers=1 + seed % 2)
    ans = ENGINE.solve(q, time_limit_seconds=5)
    assert ans.checked and ans.best_bound <= optimum == ans.objective_value
    assert verify_convergence(q, ans, 0).objective == optimum


def test_critical_path_omits_slack_and_frozen_conflicts_fail():
    data = example("schedule").problem.model_dump(mode="json")
    data["objective"] = "makespan"
    data["jobs"].append(
        {
            "id": "3",
            "due": 1,
            "operations": [{"id": "C", "choices": [{"machine": "N", "duration": 1}]}],
        }
    )
    plan = Schedule.model_validate(
        {
            "assignments": [
                {"operation": o, "machine": m, "start": t, "end": t + d}
                for o, m, t, d in [("A", "M", 0, 2), ("B", "M", 2, 3), ("C", "N", 0, 1)]
            ]
        }
    )
    data["frozen"] = [plan.assignments[0]]
    p = Scheduling.model_validate(data)
    assert list(critical_paths(p, plan)) == ["B", "A"]
    assert schedule_value(p, plan) == 5
    changed = plan.model_dump(mode="json")
    changed["assignments"][1].update(start=1, end=4)
    with pytest.raises(ArithmeticError, match="Capacity"):
        schedule_value(p, Schedule.model_validate(changed))
    changed["assignments"] = changed["assignments"][:-1]
    changed["assignments"][1].update(start=2, end=5)
    with pytest.raises(ArithmeticError, match="Missing"):
        schedule_value(p, Schedule.model_validate(changed))
    req = Portfolio(schema_version="1.5", task="portfolio", problem=p, warm_start=plan)
    r = ENGINE.solve(req)
    assert r.objective_value == 5 and verify_convergence(req, r).optimality == "verified"


def route_oracle(p):
    def distance(a, b):
        return int(hypot(a[0] - b[0], a[1] - b[1]) + 0.5)

    best = 10**12
    for order in permutations(p.stops):
        for k in range(len(order) + 1):
            paths = (order[:k], order[k:])
            if any(sum(s.demand for s in path) > p.capacity for path in paths):
                continue
            total = 0
            for path in paths:
                points = [p.depot, *[(s.x, s.y) for s in path], p.depot]
                total += sum(distance(a, b) for a, b in pairwise(points))
            best = min(best, total)
    return best


@pytest.mark.parametrize("seed", range(10))
def test_arbitrary_dual_rewards_and_column_cost(seed):
    rng = Random(seed)
    raw = example("delivery").model_dump(mode="json")
    for s in raw["problem"]["stops"]:
        s.update(x=rng.randint(-8, 8), y=rng.randint(-8, 8))
    p = ColumnDelivery.model_validate(raw)
    optimum = route_oracle(p.problem)
    for _ in range(15):
        proof = RouteProof(rewards=tuple(rng.randint(-20000, 200000) for s in p.problem.stops))
        assert replay_routes(p.problem, proof) <= optimum
        walk = walk_minimum(p.problem, distances(p.problem), proof.rewards)
        assert sum(proof.rewards) + 2 * walk <= SCALE * optimum
    result = ENGINE.solve(p, time_limit_seconds=0.4)
    assert result.best_bound <= optimum <= result.objective_value
    assert verify_convergence(p, result).exact_minimum == optimum


def test_columns_added_and_false_optimality_rejected():
    req = example("delivery")
    r = ENGINE.solve(req)
    assert sum(row["added"] for row in r.evidence["trace"]) > 0
    assert r.best_bound == 20 > r.evidence["distance_bound"]
    p = example("schedule")
    ans = ENGINE.solve(p)
    assert ans.best_bound < ans.objective_value
    forged = ans.model_copy(
        update={
            "best_bound": ans.objective_value,
            "status": "OPTIMAL",
            "evidence": {**ans.evidence, "absolute_gap": 0, "relative_gap": 0.0},
        }
    )
    with pytest.raises(ArithmeticError, match="bound"):
        verify_convergence(p, forged, 0)


def test_relaxed_walk_pricing_and_limits():
    with pytest.raises(ValidationError):
        ColumnDelivery(schema_version="1.5", task="column_delivery", problem=large_delivery(65, 0))
    q = large_delivery(13, 9).model_copy(update={"capacity": 200, "vehicles": 1})
    req = ColumnDelivery(schema_version="1.5", task="column_delivery", problem=q, rounds=3)
    r = ENGINE.solve(req, time_limit_seconds=1)
    assert r.evidence["pricing"] == "greedy"
    assert verify_convergence(req, r).feasibility == "verified"
    proof = RouteProof(rewards=(1000000,) * 13)
    assert replay_routes(q, proof) <= r.objective_value
    with pytest.raises(ArithmeticError):
        replay_routes(q, RouteProof(rewards=(1,)))
    q = q.model_copy(update={"capacity": 1})
    assert ENGINE.solve(req.model_copy(update={"problem": q})).status == "INFEASIBLE"


def test_learned_selection_is_reusable_and_respects_budget():
    train = [generate(200, k, 1).problem for k in (4, 5, 6)]
    model = train_selector(train)
    saved = Selector.model_validate_json(model.model_dump_json())
    test = generate(200, 7, 1).problem
    p = Portfolio(schema_version="1.5", task="portfolio", problem=test, selector=saved, trials=1)
    r = ENGINE.solve(p, time_limit_seconds=4)
    assert r.evidence["priority_order"] == model.order(test)
    assert r.evidence["selector"] == "nearest_neighbors"
    assert len([s for s in r.evidence["trace"] if s["move"] == "priority"]) == 1
    assert r.evidence["critical_operations"] > 0
    assert r.objective_value <= r.evidence["primary_cost"]
    assert verify_convergence(p, r, 0).feasibility == "verified"


def test_local_replay_reports_no_customer_payload(tmp_path):
    with pytest.raises(ValueError):
        private_cases(tmp_path, 5)
    rows = private_cases(ROOT / "examples" / "v06", 5)
    assert {r["cost"] for r in rows} == {3, 20}
    assert "shop1" not in json.dumps(rows) and len(rows) == 2
