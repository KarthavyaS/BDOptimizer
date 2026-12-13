"""Offline release checks with optional fresh Mittelmann runs."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--asu",
        action="store_true",
        help="Run all seven 300-second cases in addition to saved plan replay",
    )
    ap.add_argument("--workers", type=int, choices=range(1, 8), default=1)
    args = ap.parse_args()
    (ROOT / "dist").mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix="v07-", dir=ROOT / "dist"))
    print(out, flush=True)
    targets = ["bdoptimizer", "scripts", "tests", "benchmarks"]
    for cmd in [
        ["ruff", "check", *targets],
        ["ruff", "format", "--check", *targets],
        ["pyright"],
        ["pytest", "-q", "--tb=short", "--cov=bdoptimizer", "--cov-report=term"],
    ]:
        subprocess.run([sys.executable, "-m", *cmd], cwd=ROOT, check=True)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmarks.decomposition",
            "--output",
            str(out / "decomposition.json"),
        ],
        cwd=ROOT,
        check=False,
    )
    if args.asu:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "benchmarks.asu",
                "--workers",
                str(args.workers),
                "--output",
                str(out / "asu.json"),
            ],
            cwd=ROOT,
            check=True,
        )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
