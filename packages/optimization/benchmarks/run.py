"""Reproducible local workloads. Run from the installed engine environment."""

import argparse
import json
import platform
from importlib.metadata import version
from random import Random

from bdoptimizer import Allocation, OptimizationEngine, Scheduling


def allocation():
    rng = Random(17)
    sources = [{"id": f"W{i}", "product": "x", "units": 600} for i in range(20)]
    stores = [{"id": f"S{i}", "product": "x", "units": 100} for i in range(100)]
    lanes = [
        {
            "id": f"{i}-{j}",
            "source": s["id"],
            "demand": d["id"],
            "unit_cost_minor": rng.randint(1, 5000),
        }
        for i, s in enumerate(sources)
        for j, d in enumerate(stores)
    ]
    return Allocation.model_validate(
        {
            "problem_type": "allocation",
            "currency": "INR",
            "supplies": sources,
            "demands": stores,
            "lanes": lanes,
        }
    )


def schedule():
    rng = Random(17)
    machines = [{"id": str(i)} for i in range(20)]
    jobs = []
    for j in range(100):
        operations = []
        for k in range(5):
            choices = [
                {"machine": str(i), "duration": rng.randint(10, 40)}
                for i in rng.sample(range(20), 3)
            ]
            operations.append({"id": f"{j}-{k}", "choices": choices})
        jobs.append({"id": str(j), "due": rng.randint(150, 750), "operations": operations})
    return Scheduling.model_validate(
        {"problem_type": "scheduling", "horizon": 3000, "machines": machines, "jobs": jobs}
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one repetition")
    engine = OptimizationEngine()
    workloads = [allocation(), schedule()]
    failed = False
    for problem in workloads:
        for seed in range(args.repeats):
            result = engine.solve(problem, time_limit_seconds=args.seconds, seed=seed)
            failed |= result.validation_report is None or not result.validation_report.passed
            print(
                json.dumps(
                    {
                        "engine": version("bdoptimizer-engine"),
                        "python": platform.python_version(),
                        "platform": platform.system(),
                        "problem": problem.problem_type,
                        **result.model_dump(exclude={"plan"}),
                    }
                ),
                flush=True,
            )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
