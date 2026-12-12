"""Run with python -m bdoptimizer <input.json>."""

import argparse
import json
from pathlib import Path

from pydantic import ValidationError

from .certification import certify
from .engine import OptimizationEngine
from .industrial import Case, IndustrialResult
from .models_v14 import QualityResult, verify_quality


def main() -> int:
    parser = argparse.ArgumentParser(description="Solve a BDOptimizer planning specification")
    parser.add_argument("input")
    parser.add_argument("--solver", choices=["highs", "cp_sat"])
    parser.add_argument("--seconds", type=float, default=30)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--memory", help="Optional SQLite path for large_schedule")
    parser.add_argument(
        "--verify", type=Path, help="Replay a saved 1.3 or 1.4 result instead of optimizing"
    )
    parser.add_argument(
        "--states", type=int, default=100000, help="Limit on independent enumeration for --verify"
    )
    args = parser.parse_args()
    engine = OptimizationEngine()
    try:
        p = engine.load(args.input)
        if args.verify and p.schema_version == "1.4":
            replay = QualityResult.model_validate_json(args.verify.read_text(encoding="utf-8-sig"))
            print(verify_quality(p, replay, args.states).model_dump_json(indent=2))
            return 0
        if args.verify:
            if not isinstance(p, Case):
                raise ValueError("Verification requires planning 1.3")
            r = IndustrialResult.model_validate_json(args.verify.read_text(encoding="utf-8-sig"))
            report = certify(p, r, args.states)
            print(report.model_dump_json(indent=2))
            return 0
        result = engine.solve(
            p,
            solver=args.solver,
            time_limit_seconds=args.seconds,
            seed=args.seed,
            memory=args.memory,
        )
    except ArithmeticError as exc:
        print(json.dumps({"status": "VALIDATION_FAILED", "reason": str(exc)}))
        return 4
    except (ValidationError, ValueError, OSError) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "reason": str(exc)}))
        return 2
    print(result.model_dump_json(indent=2))
    if result.status in ("OPTIMAL", "FEASIBLE"):
        return 0
    return 3 if result.status == "INFEASIBLE" else 4


if __name__ == "__main__":
    raise SystemExit(main())
