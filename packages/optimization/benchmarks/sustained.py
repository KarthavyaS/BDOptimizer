"""Keep both worker slots and waiting slots occupied across successive batches."""

import argparse
import json
from concurrent.futures import FIRST_COMPLETED, wait
from math import ceil
from pathlib import Path
from time import perf_counter

from bdoptimizer import OptimizationEngine, Portfolio, SolvePool
from benchmarks.industrial import generate
from benchmarks.quality import large_delivery


def stress(jobs, workers):
    if not 1 <= workers <= 8 or jobs < workers * 2:
        raise ValueError("Use 1–8 workers and at least two jobs per worker")
    delivery = OptimizationEngine.load(Path(__file__).parents[1] / "examples/v06/delivery.json")
    inputs = [
        large_delivery(1000, 9),
        Portfolio(
            schema_version="1.5", task="portfolio", problem=generate(350, 17).problem, workers=1
        ),
        delivery,
    ]
    submitted = 0
    pending = {}
    rows = []
    start = perf_counter()
    with SolvePool(workers=workers, waiting=workers, rss_mb=768) as pool:
        while submitted < jobs or pending:
            while submitted < jobs and len(pending) < 2 * workers:
                p = inputs[submitted % len(inputs)]
                then = perf_counter()
                job = pool.submit(p, seed=submitted, seconds=4, deadline=90)
                pending[job] = (then, p.task)
                submitted += 1
            done, _ = wait(pending, return_when=FIRST_COMPLETED, timeout=100)
            if not done:
                raise TimeoutError("Pool stopped returning results")
            for f in done:
                then, task = pending.pop(f)
                r = f.result()
                rows.append(
                    {
                        "task": task,
                        "seconds": round(perf_counter() - then, 4),
                        "checked": r.checked,
                        "status": r.status,
                        "peak_bytes": r.evidence.get("worker_peak_sample_bytes"),
                        "cost": r.objective_value,
                    }
                )
    elapsed = perf_counter() - start
    times = sorted(row["seconds"] for row in rows)
    return {
        "workers": workers,
        "waiting": workers,
        "rss_mb": 768,
        "jobs": jobs,
        "elapsed": round(elapsed, 4),
        "jobs_per_second": round(jobs / elapsed, 4),
        "p50": times[ceil(0.5 * jobs) - 1],
        "p95": times[ceil(0.95 * jobs) - 1],
        "passed": len(rows) == jobs and all(row["checked"] for row in rows),
        "runs": rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jobs", type=int, default=24)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a new report file")
    result = stress(args.jobs, args.workers)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
    print({k: v for k, v in result.items() if k != "runs"})
    return int(not result["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
