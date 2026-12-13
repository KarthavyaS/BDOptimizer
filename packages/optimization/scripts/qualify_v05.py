"""Run the release checks and write new reports separately from saved baselines."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    (ROOT / "dist").mkdir(exist_ok=True)
    for args in [
        ["ruff", "check", "bdoptimizer", "tests", "scripts", "benchmarks"],
        ["pyright"],
        ["pytest", "-q", "--cov=bdoptimizer", "--cov-report=term"],
        ["benchmarks.quality", "--output", "dist/quality-v05.json"],
        ["benchmarks.concurrency", "--output", "dist/concurrency-v05.json"],
    ]:
        subprocess.run([sys.executable, "-m", *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
