"""Run correctness checks, then compare the measured workloads to a fixed baseline."""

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
        [
            "benchmarks.industrial",
            "--reference",
            "benchmarks/industrial-baseline.json",
            "--output",
            "dist/performance.json",
        ],
    ]:
        subprocess.run([sys.executable, "-m", *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
