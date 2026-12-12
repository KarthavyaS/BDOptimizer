"""Matched workload quality comparisons and a held-out historical demand replay."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from random import Random
from time import perf_counter

from bdoptimizer import (
    Delivery,
    OptimizationEngine,
    QualitySchedule,
    StochasticStock,
    verify_quality,
)
from bdoptimizer.industrial import digest
from benchmarks.industrial import generate
from benchmarks.jobshop import instances
from benchmarks.qualify import TARGETS, facilities

ROOT = Path(__file__).parent
ENGINE = OptimizationEngine()


def augerat():
    data = json.loads((ROOT / "augerat.json").read_text())
    return Delivery.model_validate(
        {
            "schema_version": "1.4",
            "task": "delivery",
            "vehicles": data["vehicles"],
            "capacity": data["capacity"],
            "depot": data["points"][0][:2],
            "stops": [
                {"id": str(i), "x": x, "y": y, "demand": q}
                for i, (x, y, q) in enumerate(data["points"][1:], 1)
            ],
        }
    )


def large_delivery(n, seed):
    rng = Random(seed)
    stops = [
        {
            "id": str(i),
            "x": rng.randint(-1000, 1000),
            "y": rng.randint(-1000, 1000),
            "demand": rng.randint(1, 8),
        }
        for i in range(n)
    ]
    return Delivery.model_validate(
        {
            "schema_version": "1.4",
            "task": "delivery",
            "vehicles": (sum(s["demand"] for s in stops) + 92) // 93,
            "capacity": 100,
            "depot": [0, 0],
            "stops": stops,
        }
    )


def measured(p, seed=0, seconds=6):
    start = perf_counter()
    r = ENGINE.solve(p, seed=seed, time_limit_seconds=seconds)
    wall = perf_counter() - start
    if not r.checked:
        raise RuntimeError((r.status, r.reason))
    verify_quality(p, r, 0)
    return {
        "status": r.status,
        "seed": seed,
        "wall": round(wall, 4),
        "seconds": seconds,
        "cost": r.objective_value,
        "bound": r.best_bound,
        "gap": r.gap,
        "input": r.input_sha256,
        **r.evidence,
    }


def schedules():
    reference = json.loads((ROOT / "industrial-final.json").read_text())
    for row in reference["runs"]:
        old = generate(row["n"], row["seed"], row["choices"])
        if digest(old) != row["hash"]:
            raise RuntimeError("Prior workload hash mismatch")
        p = QualitySchedule(
            schema_version="1.4",
            task="quality_schedule",
            problem=old.problem,
            window=old.window,
            max_operations=old.max_operations,
        )
        result = measured(p, row["seed"], row["seconds"])
        yield {
            **result,
            "v04_input": row["hash"],
            "v04_cost": row["cost"],
            "v04_bound": row["bound"],
            "v04_gap": 1 - row["bound"] / row["cost"],
        }


def seasonal(guesses, criterion):
    return StochasticStock.model_validate(
        {
            "schema_version": "1.4",
            "task": "stochastic_stock",
            "reveal": 1,
            "criterion": criterion,
            "network": {
                "schema_version": "1.3",
                "task": "stock_network",
                "products": [{"id": "units"}],
                "nodes": [
                    {
                        "id": "hub",
                        "capacity": 1200,
                        "items": [
                            {"product": "units", "price": 2, "order_limit": 1200, "demand": [0, 0]}
                        ],
                    },
                    {
                        "id": "station",
                        "capacity": 1200,
                        "items": [
                            {
                                "product": "units",
                                "price": 7,
                                "holding": 1,
                                "order_limit": 1200,
                                "demand": [0, 0],
                            }
                        ],
                    },
                ],
                "links": [
                    {
                        "id": "transfer",
                        "source": "hub",
                        "destination": "station",
                        "capacity": 1200,
                        "lead": 1,
                        "unit_cost": 1,
                    }
                ],
            },
            "paths": [
                {"id": str(i), "demand": {"hub": {"units": [0, 0]}, "station": {"units": [0, q]}}}
                for i, q in enumerate(guesses)
            ],
        }
    )


def replay():
    # Freeze year-end 1959 information. Forecast each month using past seasonal growth.
    series = json.loads((ROOT / "passenger_series.json").read_text())
    for m in range(12):
        prior = series["1959"][m]
        guesses = [
            prior + series[str(year)][m] - series[str(year - 1)][m] for year in range(1950, 1960)
        ]
        orders = {"seasonal_naive": prior}
        for criterion in ("expected", "worst_case"):
            req = seasonal(guesses, criterion)
            r = ENGINE.solve(req)
            if r.status != "OPTIMAL":
                raise RuntimeError(r.reason)
            verify_quality(req, r, 0)
            orders[criterion] = r.plan["paths"]["0"]["shipments"]["transfer"]["units"][0]
        actual = series["1960"][m]
        costs = {k: 3 * q + max(0, q - actual) + 7 * max(0, actual - q) for k, q in orders.items()}
        yield {
            "month": m + 1,
            "guesses": guesses,
            "actual": actual,
            "orders": orders,
            "realized": costs,
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    data = {
        "engine": version("bdoptimizer-engine"),
        "schedules": [],
        "published": [],
        "routing": [],
    }
    failures = []
    for row in schedules():
        data["schedules"].append(row)
        print(
            row["operation_count"], row["seed"], row["cost"], row["bound"], row["wall"], flush=True
        )
        if row["cost"] > row["v04_cost"] or row["bound"] < row["v04_bound"]:
            failures.append(row["input"])
    for name, p in instances():
        r = measured(
            QualitySchedule(schema_version="1.4", task="quality_schedule", problem=p), seconds=15
        )
        data["published"].append({"name": name, "reference": TARGETS[name], **r})
        if r["cost"] != TARGETS[name] or r["status"] != "OPTIMAL":
            failures.append(name)
    for name, p in facilities():
        r = ENGINE.solve(p, time_limit_seconds=60)
        data["published"].append(
            {
                "name": name,
                "reference": TARGETS[name],
                "method": p.method,
                "status": r.status,
                "cost": r.objective_value,
                "bound": r.best_bound,
            }
        )
        if r.objective_value != TARGETS[name] or r.status != "OPTIMAL":
            failures.append(name)
    a = measured(augerat(), seconds=8)
    data["published"].append({"name": "A-n32-k5", "reference": 784, **a})
    if a["cost"] != 784:
        failures.append("A-n32-k5")
    for count in (500, 1000):
        for seed in (17, 43):
            row = measured(large_delivery(count, seed), seed)
            data["routing"].append({"stops": count, **row})
            print("delivery", count, seed, row["cost"], row["wall"], flush=True)
    data["historical"] = list(replay())
    data["held_out_costs"] = {
        key: sum(m["realized"][key] for m in data["historical"])
        for key in ("expected", "worst_case", "seasonal_naive")
    }
    data["failures"] = failures
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    print(data["held_out_costs"], failures)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
