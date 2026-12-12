"""Deterministic scalable workloads, concurrent solves and regression gates."""

import argparse
import json
import platform
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path
from random import Random
from time import perf_counter

from bdoptimizer import OptimizationEngine
from bdoptimizer.large import LargeSchedule


def generate(n, seed, alternatives=3):
    rng = Random(seed)
    machines = [{"id": str(i), "outages": [{"start": 200, "end": 240}]} for i in range(40)]
    jobs = []
    for i in range(n // 5):
        release = rng.randrange(0, n // 5)
        jobs.append(
            {
                "id": str(i),
                "release": release,
                "due": release + rng.randrange(60, 450),
                "weight": rng.randint(1, 4),
                "operations": [
                    {
                        "id": f"{i}-{j}",
                        "choices": [
                            {"machine": str(m), "duration": rng.randint(6, 26)}
                            for m in rng.sample(range(40), alternatives)
                        ],
                    }
                    for j in range(5)
                ],
            }
        )
    return LargeSchedule.model_validate(
        {
            "schema_version": "1.3",
            "task": "large_schedule",
            "problem": {
                "problem_type": "scheduling",
                "horizon": n * 10,
                "machines": machines,
                "jobs": jobs,
            },
            "window": 120,
            "max_operations": 96,
        }
    )


def measure(spec):
    n, seed, choices, seconds = spec
    p = generate(n, seed, choices)
    start = perf_counter()
    r = OptimizationEngine().solve(p, seed=seed, time_limit_seconds=seconds)
    elapsed = perf_counter() - start
    return {
        "n": n,
        "seed": seed,
        "choices": choices,
        "seconds": seconds,
        "wall": round(elapsed, 4),
        "status": r.status,
        "cost": r.objective_value,
        "bound": r.best_bound,
        "hash": r.input_sha256,
        "checked": r.checked,
        **r.evidence,
    }


def regressions(rows, reference, slowdown=1.75, excess=0.03):
    failures = []
    index = {r["hash"]: r for r in reference}
    if reference and {r["hash"] for r in rows} != set(index):
        failures.append("Workloads differ")
    for r in rows:
        tag = f"{r['n']}/{r['seed']}"
        if not r["checked"] or r["cost"] is None or r["status"] not in ("FEASIBLE", "OPTIMAL"):
            failures.append(tag + " unchecked")
            continue
        if r["max_window_operations"] > 96 or r["cost"] > min(
            r["policy_costs"].values(), default=r["cost"]
        ):
            failures.append(tag + " window or incumbent regression")
        base = index.get(r["hash"])
        if base:
            if base["seconds"] != r["seconds"] or base["seed"] != r["seed"]:
                failures.append(tag + " settings differ")
            if r["wall"] > base["wall"] * slowdown:
                failures.append(tag + " runtime regression")
            if r["cost"] > base["cost"] * (1 + excess):
                failures.append(tag + " quality regression")
    return failures


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path)
    ap.add_argument("--reference", type=Path)
    ap.add_argument("--seconds", type=float, default=6)
    args = ap.parse_args()
    if args.reference and args.output and args.reference.resolve() == args.output.resolve():
        ap.error("Use a separate output path to preserve the reference")
    old = json.loads(args.reference.read_text()) if args.reference else {}
    if args.reference and (not old.get("runs") or not old.get("concurrent") or old.get("failures")):
        ap.error("Reference must contain a passing serial and concurrent run")
    workloads = [
        (n, seed, c, args.seconds)
        for n, c in [(10000, 2), (12500, 4), (20000, 3)]
        for seed in (17, 43)
    ]
    rows = [measure(spec) for spec in workloads]
    with ProcessPoolExecutor(2) as pool:
        concurrent = list(pool.map(measure, workloads[:2]))
    errors = regressions(rows, old.get("runs", [])) + regressions(
        concurrent, old.get("concurrent", [])
    )
    report = {
        "platform": platform.system(),
        "python": platform.python_version(),
        "engine": version("bdoptimizer-engine"),
        "ortools": version("ortools"),
        "runs": rows,
        "concurrent": concurrent,
        "failures": errors,
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    for row in rows + concurrent:
        print(
            row["n"],
            row["seed"],
            row["status"],
            row["cost"],
            row["bound"],
            row["wall"],
            row.get("max_window_operations"),
        )
    print(errors)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
