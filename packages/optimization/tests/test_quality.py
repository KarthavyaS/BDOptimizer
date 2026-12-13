import json
from pathlib import Path
from random import Random

import pytest
from pydantic import TypeAdapter

from bdoptimizer import Delivery, OptimizationEngine, Quality, QualitySchedule, verify_quality
from bdoptimizer.certification import Counter, timetables
from bdoptimizer.core import Options
from bdoptimizer.delivery import Trips, matrix, route_bound
from bdoptimizer.dual import PriceProof, price_bound, verify_prices
from bdoptimizer.large import LargeSchedule
from bdoptimizer.models_v14 import permutations_oracle
from bdoptimizer.run import Budget
from bdoptimizer.uncertain import StockPolicy
from benchmarks.quality import augerat, large_delivery, seasonal

ENGINE = OptimizationEngine()
ROOT = Path(__file__).parents[1]
VALIDATE = TypeAdapter(Quality)


def example(name):
    return json.loads((ROOT / "examples" / "v05" / f"{name}.json").read_text())


@pytest.mark.parametrize("name", ["schedule", "inventory", "robust", "delivery"])
def test_fixtures(name):
    p = VALIDATE.validate_python(example(name))
    r = ENGINE.solve(p)
    assert r.status == "OPTIMAL" and r.checked and r.gap == 0
    proof = verify_quality(p, r)
    assert proof.feasibility == "verified"
    if name in ("schedule", "delivery"):
        assert proof.optimality == "verified"
    else:
        assert proof.optimality == "unverified"
    assert ENGINE.solve(p, time_limit_seconds=1e-9).status == "UNKNOWN"
    with pytest.raises(ArithmeticError):
        verify_quality(p, r.model_copy(update={"objective_value": r.objective_value + 1}))
    with pytest.raises(ValueError):
        ENGINE.solve(p, solver="highs")


def test_adversarial_capacity_prices_against_exhaustive_oracle():
    rng = Random(17)
    for _ in range(50):
        d = example("schedule")
        base = d["problem"]
        base.update(horizon=12)
        base["machines"][0]["outages"] = [{"start": 4, "end": 6}]
        for j in base["jobs"]:
            j.update(
                weight=rng.randint(1, 8),
                due=rng.randrange(8),
                return_minutes=rng.randrange(2),
                release=rng.randrange(4),
            )
        p = QualitySchedule.model_validate(d)
        exact = min(
            timetables(
                LargeSchedule(schema_version="1.3", task="large_schedule", problem=p.problem),
                Counter(5000),
            )
        )
        value, proof = price_bound(p.problem, Budget(Options()), bins=6)
        assert verify_prices(p.problem, proof) == value <= exact
        # A certificate must hold for arbitrary nonnegative prices, including spikes.
        for _ in range(7):
            proposed = PriceProof(
                width=rng.randint(1, 4), prices=tuple(rng.randrange(15000) for _ in range(6))
            )
            assert verify_prices(p.problem, proposed) <= exact
        r = ENGINE.solve(p)
        assert r.status == "OPTIMAL" and r.objective_value == exact


def test_certificate_tamper_detection():
    p = VALIDATE.validate_python(example("schedule"))
    r = ENGINE.solve(p)
    r.evidence["price_bound"] += 1
    with pytest.raises(ArithmeticError):
        verify_quality(p, r)


def test_hybrid_keeps_incumbent_and_frozen_assignments():
    from benchmarks.industrial import generate

    base = generate(150, 52)
    seed = ENGINE.solve(base)
    d = base.problem.model_dump(mode="json")
    d["frozen"] = seed.plan["assignments"][:5]
    p = QualitySchedule.model_validate(
        {"schema_version": "1.4", "task": "quality_schedule", "problem": d, "warm_start": seed.plan}
    )
    r = ENGINE.solve(p, time_limit_seconds=3)
    assert r.checked and r.evidence["algorithm"] == "hybrid"
    assert r.objective_value <= seed.objective_value
    assert all(a in r.plan["assignments"] for a in d["frozen"])
    assert verify_quality(p, r).optimality in ("verified", "unverified")


def test_random_partitions_with_rounded_distances():
    rng = Random(48)
    for _ in range(24):
        d = example("delivery")
        d["capacity"] = rng.randint(3, 11)
        for stop in d["stops"]:
            stop.update(x=rng.randrange(-3, 4), y=rng.randrange(-3, 4), demand=rng.randint(1, 4))
        p = Delivery.model_validate(d)
        expected = min(permutations_oracle(p, Counter(5000)), default=None)
        result = ENGINE.solve(p)
        assert result.status == ("OPTIMAL" if expected is not None else "INFEASIBLE")
        assert result.objective_value == expected
        if expected is not None:
            assert route_bound(matrix(p), [0] + [k.demand for k in p.stops], p.capacity) <= expected


def test_single_customer_round_trip():
    d = example("delivery")
    d["stops"] = d["stops"][:1]
    p = Delivery.model_validate(d)
    r = ENGINE.solve(p)
    assert r.objective_value == 6 and r.best_bound == 6
    with pytest.raises(ArithmeticError):
        p.audit(Trips(routes=(("shop1", "shop1"),)))


def test_capacity_infeasible_despite_total():
    d = example("delivery")
    d["stops"] = d["stops"][:3]
    for s in d["stops"]:
        s["demand"] = 4
    assert ENGINE.solve(Delivery.model_validate(d)).status == "INFEASIBLE"


def test_published_routing_independent_cost():
    from math import hypot

    p = augerat()
    r = ENGINE.solve(p, time_limit_seconds=6)
    assert r.status == "FEASIBLE" and r.checked and r.best_bound <= 784
    points = json.loads((ROOT / "benchmarks" / "augerat.json").read_text())["points"]
    visited = []
    total = 0
    assert len(r.plan["routes"]) <= 5
    for route in r.plan["routes"]:
        ids = list(map(int, route))
        assert sum(points[k][2] for k in ids) <= 100
        visited.extend(ids)
        for i, j in zip([0, *ids], [*ids, 0], strict=True):
            total += int(hypot(points[i][0] - points[j][0], points[i][1] - points[j][1]) + 0.5)
    assert sorted(visited) == list(range(1, 32))
    assert total == r.objective_value == 784


def test_large_route():
    p = large_delivery(1000, 17)
    r = ENGINE.solve(p, time_limit_seconds=6)
    assert r.checked and r.evidence["algorithm"] == "sweep"
    assert sum(map(len, r.plan["routes"])) == 1000
    assert max(r.evidence["loads"]) <= p.capacity
    assert verify_quality(p, r).optimality == "unverified"


@pytest.mark.parametrize("method", ["expected", "worst_case"])
def test_two_stage_no_foresight_against_integer_oracle(method):
    rng = Random(42)
    for _ in range(12):
        demand = [rng.randrange(1, 14) for _ in range(4)]
        p = seasonal(demand, method)
        r = ENGINE.solve(p)

        def realized(q, d):
            return q * 3 + max(0, q - d) + 7 * max(0, d - q)

        aggregate = sum if method == "expected" else max
        target = min(aggregate(realized(q, d) for d in demand) for q in range(max(demand) + 1))
        assert r.status == "OPTIMAL" and r.objective_value == target
        assert len({x["shipments"]["transfer"]["units"][0] for x in r.plan["paths"].values()}) == 1


def test_divergent_individually_valid_ledgers_are_rejected():
    p = VALIDATE.validate_python(example("inventory"))
    r = ENGINE.solve(p)
    other = ENGINE.solve(VALIDATE.validate_python(example("robust")))
    for k in ("costs", "paths"):
        r.plan[k]["busy"] = other.plan[k]["busy"]
    with pytest.raises(ArithmeticError, match="future"):
        p.audit(StockPolicy.model_validate(r.plan))


def test_reveal_validation_and_zero_cost():
    d = example("inventory")
    d["reveal"] = 2
    d["paths"][0]["demand"]["store"]["tea"][0] = 1
    with pytest.raises(ValueError):
        VALIDATE.validate_python(d)
    p = seasonal([0, 0], "expected")
    assert ENGINE.solve(p).objective_value == 0


def test_hybrid_must_exercise_crossover_and_keep_quality():
    from benchmarks.industrial import generate

    d = generate(200, 16).problem.model_dump(mode="json")
    for j in d["jobs"]:
        j["due"] = j["release"] + 10
    p = QualitySchedule.model_validate(
        {"schema_version": "1.4", "task": "quality_schedule", "problem": d, "trials": 10}
    )
    r = ENGINE.solve(p, time_limit_seconds=12, seed=7)
    assert r.checked and r.evidence["algorithm"] == "hybrid"
    trace = r.evidence["trace"]
    moves = {s["move"] for s in trace}
    assert {"priority", "crossover", "reinsertion", "cp_sat"} <= moves
    assert [s["best"] for s in trace] == sorted((s["best"] for s in trace), reverse=True)
    assert r.objective_value == min(s["score"] for s in trace)
    assert r.best_bound >= r.evidence["previous_bound"]
    assert verify_quality(p, r, 0).feasibility == "verified"


def test_jobshop_exact_proof():
    from benchmarks.jobshop import instances

    name, problem = next((n, p) for n, p in instances() if n == "ft06")
    p = QualitySchedule(schema_version="1.4", task="quality_schedule", problem=problem)
    r = ENGINE.solve(p)
    assert name == "ft06" and r.evidence["algorithm"] == "exact"
    assert r.status == "OPTIMAL" and r.objective_value == r.best_bound == 55


def test_exact_failure_and_hybrid_uncertainty():
    d = example("schedule")
    d["problem"]["horizon"] = 1
    r = ENGINE.solve(VALIDATE.validate_python(d))
    assert r.status == "INFEASIBLE" and not r.checked
    d["method"] = "hybrid"
    assert ENGINE.solve(VALIDATE.validate_python(d)).status == "UNKNOWN"
