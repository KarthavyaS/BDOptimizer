"""Run the three included OR-Library instances, in one-based machine notation."""

import argparse
import json
from pathlib import Path

from bdoptimizer import OptimizationEngine, Scheduling, schedule_bounds


def instances():
    source = json.loads(Path(__file__).with_name("orlib.json").read_text())
    for name, rows in source.items():
        horizon = sum(d for row in rows for _, d in row)
        ids = sorted({i for row in rows for i, _ in row})
        jobs = [
            {
                "id": str(j),
                "due": horizon,
                "operations": [
                    {"id": f"{j}-{k}", "choices": [{"machine": str(i), "duration": duration}]}
                    for k, (i, duration) in enumerate(row)
                ],
            }
            for j, row in enumerate(rows)
        ]
        yield (
            name,
            Scheduling.model_validate(
                {
                    "problem_type": "scheduling",
                    "horizon": horizon,
                    "objective": "makespan",
                    "machines": [{"id": str(i)} for i in ids],
                    "jobs": jobs,
                }
            ),
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=10)
    args = parser.parse_args()
    engine = OptimizationEngine()
    for name, p in instances():
        r = engine.solve(p, time_limit_seconds=args.seconds)
        print(
            json.dumps(
                {
                    "instance": name,
                    "static_lower_bound": schedule_bounds(p)["makespan"],
                    **r.model_dump(exclude={"plan"}),
                }
            )
        )


if __name__ == "__main__":
    main()
