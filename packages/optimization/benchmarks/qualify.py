"""Reproducible benchmark comparison. Output one JSON object per run."""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

from bdoptimizer import Facility, OptimizationEngine, Search
from benchmarks.jobshop import instances
from benchmarks.run import schedule

ROOT = Path(__file__).parent
TARGETS = {
    "ft06": 55,
    "la01": 666,
    "la02": 655,
    "cap41": 83235550,
    "cap61": 74609260,
    "cap74": 82798158,
}


def facilities():
    data = json.loads((ROOT / "cap41.json").read_text())
    for name, rows in {
        "cap41": data["supplies"],
        **json.loads((ROOT / "variants.json").read_text()),
    }.items():
        for method in ("benders", "milp"):
            yield (
                name,
                Facility(
                    schema_version="1.2",
                    task="facility",
                    method=method,
                    supplies=rows,
                    clients=data["clients"],
                ),
            )


def cases():
    yield from facilities()
    large = schedule()
    for name, problem in [*instances(), ("synthetic500", large)]:
        for method in ("exact", "lns", "alns"):
            yield (
                name,
                Search.model_validate(
                    {
                        "schema_version": "1.2",
                        "task": "schedule_search",
                        "problem": problem,
                        "method": method,
                        "iterations": 15 if name == "synthetic500" else 32,
                        "neighborhood": max(12, sum(len(j.operations) for j in problem.jobs) // 5),
                    }
                ),
            )

    # A smaller shop with worker competition, a delayed receipt and 100 skill requirements.
    dense = large.model_dump(mode="json")
    dense["jobs"] = dense["jobs"][:20]
    people = [
        {
            "id": f"W{i}",
            "skills": ["operator"],
            "max_minutes": 600,
            "shifts": [{"start": 0, "end": 850}],
            "rest": 2,
        }
        for i in range(6)
    ]
    ids = [op["id"] for j in dense["jobs"] for op in j["operations"]]
    needs = [{"skill": "operator", "target": op} for op in ids]
    rules = [
        {
            "type": "material",
            "id": "parts",
            "initial": 20,
            "receipts": [{"at": 110, "units": 80}],
            "usage": [{"operation": op, "units": 1} for op in ids],
        }
    ]
    for method in ("exact", "alns"):
        yield (
            "staffed100",
            Search.model_validate(
                {
                    "schema_version": "1.2",
                    "task": "schedule_search",
                    "problem": dense,
                    "employees": people,
                    "needs": needs,
                    "constraints": rules,
                    "method": method,
                }
            ),
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    if args.repeats <= 0:
        ap.error("Expected a positive repeat count")
    rows = []
    failed = False
    for name, req in cases():
        target = TARGETS.get(name)
        for seed in range(args.repeats):
            r = OptimizationEngine().solve(req, time_limit_seconds=args.seconds, seed=seed)
            value = r.objective_value
            gap = (value - target) / target if value is not None and target else None
            failed |= not r.checked or (
                target is not None
                and (
                    value is None
                    or value < target
                    or (req.method in ("milp", "benders", "exact") and r.status != "OPTIMAL")
                    or (r.status == "OPTIMAL" and value != target)
                )
            )
            row = {
                "instance": name,
                "seed": seed,
                "seconds": args.seconds,
                "method": req.method,
                "status": r.status,
                "cost": value,
                "bound": r.best_bound,
                "target": target,
                "relative_excess": gap,
                "elapsed": round(r.elapsed_seconds, 5),
                "checked": r.checked,
                "baseline": r.evidence.get("initial_score"),
                "cuts": r.evidence.get("cuts"),
                "sha256": r.input_sha256,
            }
            rows.append(row)
            print(json.dumps(row), flush=True)
    if args.output:
        args.output.write_text(
            json.dumps(
                {
                    "versions": {
                        p: version(p) for p in ("bdoptimizer-engine", "ortools", "highspy")
                    },
                    "passed": not failed,
                    "runs": rows,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
