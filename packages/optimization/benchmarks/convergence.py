"""Matched 0.5.0 regression gates and optional private workload replay."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from bdoptimizer import (
    ColumnDelivery,
    OptimizationEngine,
    Portfolio,
    QualitySchedule,
    train_selector,
    verify_convergence,
    verify_quality,
)
from bdoptimizer.industrial import digest
from benchmarks.industrial import generate
from benchmarks.quality import augerat, large_delivery

ROOT = Path(__file__).parent
ENGINE = OptimizationEngine()


def run(p, seed, seconds):
    start = perf_counter()
    r = ENGINE.solve(p, seed=seed, time_limit_seconds=seconds)
    elapsed = perf_counter() - start
    if not r.checked:
        raise RuntimeError(f"Unchecked solve {r.status}")
    audit = verify_convergence if p.schema_version == "1.5" else verify_quality
    c = audit(p, r, 0)
    return {
        "input": r.input_sha256,
        "seconds": seconds,
        "seed": seed,
        "wall": round(elapsed, 4),
        "cost": r.objective_value,
        "bound": r.best_bound,
        "gap": r.gap,
        "status": r.status,
        "feasibility": c.feasibility,
        "optimality": c.optimality,
    }


def matched():
    before = json.loads((ROOT / "quality-results.json").read_text())
    config = json.loads((ROOT / "industrial-final.json").read_text())
    configs = {r["hash"]: r for r in config["runs"]}
    if len(configs) != 6 or {r["v04_input"] for r in before["schedules"]} != set(configs):
        raise RuntimeError("Changed reference workloads")
    for old in before["schedules"]:
        seed = old["seed"]
        cfg = configs[old["v04_input"]]
        original = generate(cfg["n"], seed, cfg["choices"])
        previous = QualitySchedule(
            schema_version="1.4", task="quality_schedule", problem=original.problem
        )
        if digest(previous) != old["input"] or digest(original) != cfg["hash"]:
            raise RuntimeError("Workload hash mismatch")
        p = Portfolio(schema_version="1.5", task="portfolio", problem=original.problem)
        row = run(p, seed, old["seconds"])
        row.update(
            operations=cfg["n"],
            previous_hash=old["input"],
            previous_cost=old["cost"],
            previous_bound=old["bound"],
            previous_gap=old["gap"],
        )
        print(row, flush=True)
        yield row


def learned():
    model = train_selector(
        generate(n, seed, k).problem for n in (250, 600) for k in (1, 2, 4) for seed in (7, 23)
    )
    rows = []
    for k in (1, 2, 4):
        p = Portfolio(
            schema_version="1.5",
            task="portfolio",
            problem=generate(500, 31, k).problem,
            trials=1,
            window=0,
        )
        costs = []
        for profile in (None, model):
            q = p.model_copy(update={"selector": profile})
            r = ENGINE.solve(q, time_limit_seconds=4)
            verify_convergence(q, r, 0)
            costs.append(r.objective_value)
        rows.append(
            {
                "choices": k,
                "default": costs[0],
                "learned": costs[1],
                "ranking": model.order(p.problem),
            }
        )
    return {"training_count": len(model.rows), "holdout": rows}


def private_cases(folder, seconds):
    # Keep only hashes and aggregate metrics. Never copy customer inputs to reports.
    rows = []
    for path in sorted(folder.glob("*.json")):
        p = ENGINE.load(path)
        if p.schema_version not in ("1.4", "1.5"):
            raise ValueError("Replay requires Planning 1.4 or 1.5")
        rows.append(run(p, 0, seconds))
    if not rows:
        raise ValueError("No requests found")
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--seconds", type=float, default=30)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a fresh report path")
    report = {"engine": version("bdoptimizer-engine")}
    failures = []
    if args.cases:
        report["user_supplied"] = private_cases(args.cases, args.seconds)
    else:
        report["schedules"] = list(matched())
        for r in report["schedules"]:
            if (
                r["cost"] > r["previous_cost"]
                or r["bound"] < r["previous_bound"]
                or r["gap"] >= r["previous_gap"]
            ):
                failures.append(r["input"])
        p = ColumnDelivery(
            schema_version="1.5", task="column_delivery", problem=augerat(), rounds=35
        )
        row = run(p, 0, 8)
        report["A-n32-k5"] = row
        if row["cost"] != 784 or row["bound"] <= 445:
            failures.append("A-n32-k5")
        report["delivery_3000"] = run(large_delivery(3000, 17), 17, 12)
        report["selection"] = learned()
    report["failures"] = failures
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
    print("Failures", failures)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
