"""ASU Mittelmann CVRP benchmark, complete 300-second X group, 4 Aug 2026."""

import argparse
import json
import platform
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from importlib.metadata import version
from itertools import pairwise
from math import exp, isqrt, log
from pathlib import Path
from time import perf_counter

from bdoptimizer.decomposed import solve_decomposed
from bdoptimizer.industrial import digest
from bdoptimizer.recombine import RouteSearch

SOURCE = "https://plato.asu.edu/ftp/hex_hgs.html"
DATA = Path(__file__).with_name("asu-x.json")


def cases():
    rows = json.loads(DATA.read_text())
    if (
        sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        != "37cd797914458aaef3ab95c670e72ac13a96a74cea3fc6fa25ae52d517fbfd02"
    ):
        raise ValueError("ASU benchmark inputs or references changed")
    return rows


def request(case):
    pts = case["points"]
    return RouteSearch.model_validate(
        {
            "schema_version": "1.6",
            "task": "route_search",
            "problem": {
                "schema_version": "1.4",
                "task": "delivery",
                "capacity": case["capacity"],
                "vehicles": len(pts) - 1,
                "depot": pts[0][:2],
                "stops": [
                    {"id": str(i), "x": x, "y": y, "demand": q}
                    for i, (x, y, q) in enumerate(pts[1:], 1)
                ],
            },
        }
    )


def replay(case, routes):
    pts = case["points"]
    total = 0
    if sorted(i for path in routes for i in path) != list(range(1, len(pts))):
        raise ValueError("Customer coverage")
    for path in routes:
        if not path or sum(pts[i][2] for i in path) > case["capacity"]:
            raise ValueError("Route capacity")
        for i, j in pairwise([0, *path, 0]):
            x, y, _ = pts[i]
            a, b, _ = pts[j]
            total += (isqrt(4 * ((x - a) ** 2 + (y - b) ** 2)) + 1) // 2
    return total


def measure(args):
    case, seconds = args
    p = request(case)
    start = perf_counter()
    r = solve_decomposed(p, seconds, 1)
    wall = perf_counter() - start
    if not r.checked or r.input_sha256 != digest(p):
        raise RuntimeError((case["name"], r.reason))
    routes = [[int(i) for i in path] for path in r.plan["routes"]]
    cost = replay(case, routes)
    if cost != r.objective_value or cost < case["bks"]:
        raise ArithmeticError("Cost or source mismatch")
    row = {
        "name": case["name"],
        "input": r.input_sha256,
        "cost": cost,
        "reference": case["bks"],
        "gap_percent": 100 * (cost - case["bks"]) / case["bks"],
        "bound": r.best_bound,
        "proof_gap": r.gap,
        "seconds": seconds,
        "wall": round(wall, 4),
        "seed": 1,
        "status": r.status,
        "vehicles": len(routes),
        "routes": routes,
        "trace": r.evidence["trace"],
    }
    print(row["name"], cost, row["gap_percent"], len(routes), flush=True)
    return row


def shifted(values):
    return exp(sum(log(max(1, v + 10)) for v in values) / len(values)) - 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=300)
    ap.add_argument("--workers", type=int, choices=range(1, 8), default=1)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    if args.output.exists():
        raise ValueError("Choose a fresh report path")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(measure, [(case, args.seconds) for case in cases()]))
    report = {
        "source": SOURCE,
        "group": "CVRPLIB X first seven",
        "engine": version("bdoptimizer-engine"),
        "ortools": version("ortools"),
        "python": platform.python_version(),
        "platform": platform.system(),
        "workers": args.workers,
        "shifted_gap_percent": shifted([x["gap_percent"] for x in rows]),
        "runs": rows,
    }
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2)
    print("Unscaled shifted geometric mean of percent gaps", report["shifted_gap_percent"])


if __name__ == "__main__":
    main()
