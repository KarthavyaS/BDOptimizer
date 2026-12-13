"""Compare against the frozen 0.6 report without changing the workload or seed."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from bdoptimizer import DecomposedSchedule, OptimizationEngine, Portfolio, verify_decomposition
from bdoptimizer.industrial import digest
from benchmarks.industrial import generate

ROOT = Path(__file__).parent


def matched():
    source = json.loads((ROOT / "convergence-results.json").read_text())["schedules"]
    previous = json.loads((ROOT / "industrial-final.json").read_text())["runs"]
    index = {(row["n"], row["seed"]): row for row in previous}
    if len(source) != 6 or set(index) != {(r["operations"], r["seed"]) for r in source}:
        raise ValueError("Missing workloads")
    for row in source:
        n, seed = row["operations"], row["seed"]
        settings = index[n, seed]
        p = generate(n, seed, settings["choices"]).problem
        old = Portfolio(schema_version="1.5", task="portfolio", problem=p)
        if digest(old) != row["input"] or settings["seconds"] != row["seconds"]:
            raise ValueError("Workload mismatch")
        req = DecomposedSchedule(schema_version="1.6", task="decomposed_schedule", problem=p)
        start = perf_counter()
        r = OptimizationEngine().solve(req, time_limit_seconds=row["seconds"], seed=seed)
        wall = perf_counter() - start
        cert = verify_decomposition(req, r)
        yield {
            "operations": n,
            "seed": seed,
            "seconds": row["seconds"],
            "wall": round(wall, 4),
            "input": r.input_sha256,
            "previous_hash": row["input"],
            "cost": r.objective_value,
            "bound": r.best_bound,
            "gap": r.gap,
            "previous_cost": row["cost"],
            "previous_bound": row["bound"],
            "previous_gap": row["gap"],
            "feasibility": cert.feasibility,
            "optimality": cert.optimality,
            "bottlenecks": r.evidence["bottlenecks"],
            "machine_bound": r.evidence.get("machine_bound"),
            "feedback": r.evidence.get("price_guided_cost"),
        }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    if args.output.exists():
        raise ValueError("Choose a fresh output path")
    rows = []
    for x in matched():
        rows.append(x)
        print(
            x["operations"],
            x["seed"],
            x["cost"],
            x["bound"],
            x["machine_bound"],
            x["gap"],
            x["wall"],
            flush=True,
        )
    failures = [
        r["input"]
        for r in rows
        if r["gap"] > r["previous_gap"]
        or r["cost"] > r["previous_cost"]
        or r["bound"] < r["previous_bound"]
    ]
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as f:
        json.dump(
            {"engine": version("bdoptimizer-engine"), "schedules": rows, "regressions": failures},
            f,
            indent=2,
        )
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
