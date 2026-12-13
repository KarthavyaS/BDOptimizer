"""Run all checks in order to avoid benchmarking while tests are active."""

import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]


def main():
    (ROOT / "dist").mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix="v06-", dir=ROOT / "dist"))
    print("New qualification directory", out, flush=True)
    targets = ["bdoptimizer", "scripts", "tests", "benchmarks"]
    for args in [
        ["ruff", "check", *targets],
        ["ruff", "format", "--check", *targets],
        ["pyright"],
        ["pytest", "-q", "--tb=short", "--cov=bdoptimizer", "--cov-report=term"],
        ["benchmarks.convergence", "--output", str(out / "convergence-results.json")],
        ["benchmarks.sustained", "--output", str(out / "sustained-results.json")],
    ]:
        subprocess.run([sys.executable, "-m", *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
