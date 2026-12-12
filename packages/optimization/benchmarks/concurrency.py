"""A bounded local concurrency check, including backpressure and timed cancellation."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from bdoptimizer import Busy, SolvePool
from benchmarks.quality import large_delivery


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    cases = [large_delivery(1000, seed) for seed in range(4)]
    start = perf_counter()
    rows = []
    with SolvePool(workers=2, waiting=2, rss_mb=768) as pool:
        jobs = [pool.submit(case, seconds=6, deadline=90) for case in cases]
        refused = False
        try:
            pool.submit(cases[0])
        except Busy:
            refused = True
        for job in jobs:
            r = job.result(timeout=100)
            rows.append(
                {
                    "checked": r.checked,
                    "cost": r.objective_value,
                    "status": r.status,
                    "hash": r.input_sha256,
                    "peak_sample": r.evidence["worker_peak_sample_bytes"],
                }
            )
        timed_out = False
        try:
            pool.submit(cases[0], deadline=0.02).result(timeout=10)
        except TimeoutError:
            timed_out = True
    passed = refused and timed_out and all(row["checked"] for row in rows)
    report = {
        "workers": 2,
        "queue": 2,
        "memory_mib_per_worker": 768,
        "elapsed": perf_counter() - start,
        "jobs": rows,
        "overflow_rejected": refused,
        "timeout": timed_out,
        "passed": passed,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(report)
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
