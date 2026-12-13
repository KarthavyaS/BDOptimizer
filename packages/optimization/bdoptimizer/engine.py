"""Public engine API. Only checked plans cross the result boundary."""

import json
from collections.abc import Callable
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any

from pydantic import TypeAdapter

from . import solvers
from .advanced import Analysis, analyze
from .allocation import Allocation, AllocationResult
from .baseline import greedy_cost
from .checks import check_allocation
from .compiler import compile_allocation
from .core import Backend, Check, Options, Report
from .decomposed import DecomposedResult, solve_decomposed
from .diagnostics import precheck
from .execution import Experiment, run_experiment
from .industrial import Case, IndustrialResult, run_industrial
from .inventory import (
    Inventory,
    InventoryResult,
    check_inventory,
    compile_inventory,
    decode_inventory,
)
from .large import LargeSchedule
from .models_v13 import Industrial
from .models_v14 import Quality, QualityResult
from .models_v15 import Convergence, ConvergenceResult
from .models_v16 import Decomposition
from .policy import BaseProblem, PlanningSpec
from .routing import Routing, RoutingResult, check_routes, decode_routes, solve_routes
from .run import Budget, Request, Result
from .scheduling import (
    ScheduleResult,
    Scheduling,
    check_schedule,
    decode_schedule,
    dispatch,
    solve_schedule,
)


def validate_evidence(raw: solvers.Outcome, check: Check, baseline: int | None) -> Check:
    errors = list(check.errors)
    if raw.objective is None:
        errors.append("Missing solver objective")
    if raw.bound is not None and raw.bound > check.objective + 1e-6:
        errors.append("Lower bound exceeds feasible cost")
    if raw.status == "OPTIMAL":
        if raw.bound is None or abs(raw.bound - check.objective) > 1e-6:
            errors.append("Optimality bound does not match cost")
        if baseline is not None and check.objective > baseline:
            errors.append("Claimed optimum is worse than the checked baseline")
    return Check(errors=tuple(errors), objective=check.objective)


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("Duplicate JSON field")
    return data


Problem = BaseProblem
SPEC = TypeAdapter(Problem)
AnyRequest = (
    Problem | PlanningSpec | Experiment | Industrial | Quality | Convergence | Decomposition
)
REQUEST = TypeAdapter(AnyRequest)


class OptimizationEngine:
    @staticmethod
    def load(path: str | Path) -> AnyRequest:
        return REQUEST.validate_python(
            json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_object)
        )

    def solve(
        self,
        problem: AnyRequest,
        *,
        solver: Backend | None = None,
        time_limit_seconds: float = 30.0,
        seed: int = 0,
        memory: str | Path | None = None,
    ) -> (
        AllocationResult
        | ScheduleResult
        | InventoryResult
        | RoutingResult
        | Analysis
        | Result
        | IndustrialResult
        | QualityResult
        | ConvergenceResult
        | DecomposedResult
    ):
        start = perf_counter()
        p = REQUEST.validate_python(problem)
        if memory is not None and not isinstance(p, LargeSchedule):
            raise ValueError("Only large_schedule accepts an experience database")
        if p.schema_version == "1.6":
            if solver is not None:
                raise ValueError("Planning 1.6 selects its backend")
            return solve_decomposed(p, time_limit_seconds, seed)
        if p.schema_version == "1.4" or p.schema_version == "1.5":
            if solver is not None:
                raise ValueError(f"Choose a task method for planning {p.schema_version}")
            return run_industrial(
                p,
                Budget(
                    Options(time_limit_seconds=time_limit_seconds, seed=seed, solver="cp_sat"),
                    start,
                ),
                result_type=QualityResult if p.schema_version == "1.4" else ConvergenceResult,
            )
        if isinstance(p, Case):
            if solver is not None:
                raise ValueError("Planning 1.3 selects its backend per task")
            return run_industrial(
                p,
                Budget(
                    Options(time_limit_seconds=time_limit_seconds, seed=seed, solver="cp_sat"),
                    start,
                ),
                Path(memory) if memory is not None else None,
            )
        if isinstance(p, Request):
            if solver is not None:
                raise ValueError("Use task-specific method for 1.2")
            return run_experiment(
                p, Budget(Options(time_limit_seconds=time_limit_seconds, seed=seed), start)
            )
        if isinstance(p, PlanningSpec):
            if solver is not None and solver != "cp_sat":
                raise ValueError("Advanced policies require cp_sat")
            return analyze(
                p, Options(solver="cp_sat", time_limit_seconds=time_limit_seconds, seed=seed)
            )
        default: Backend = "cp_sat" if isinstance(p, (Scheduling, Routing)) else "highs"
        options = Options(
            solver=default if solver is None else solver,
            time_limit_seconds=time_limit_seconds,
            seed=seed,
        )
        metadata: dict[str, Any] = {
            "solver": solvers.version(options),
            "options": options,
            "input_sha256": sha256(p.model_dump_json().encode()).hexdigest(),
        }
        if isinstance(p, Allocation):
            metadata["currency"] = p.currency
            reasons = precheck(p)
            if reasons:
                return AllocationResult(
                    **metadata,
                    status="INFEASIBLE",
                    reason=" | ".join(reasons),
                    elapsed_seconds=perf_counter() - start,
                )
            model = compile_allocation(p)
            return _execute(
                start,
                metadata,
                AllocationResult,
                partial(solvers.solve_model, model, options),
                model.decode,
                partial(check_allocation, p),
                greedy_cost(p),
            )
        if isinstance(p, Inventory):
            metadata["currency"] = p.currency
            return _execute(
                start,
                metadata,
                InventoryResult,
                partial(solvers.solve_model, compile_inventory(p), options),
                partial(decode_inventory, p),
                partial(check_inventory, p),
            )
        if options.solver != "cp_sat":
            raise ValueError(f"{p.problem_type} requires cp_sat")
        if isinstance(p, Routing):
            return _execute(
                start,
                metadata,
                RoutingResult,
                partial(solve_routes, p, options),
                partial(decode_routes, p),
                partial(check_routes, p),
            )
        metadata["objective"] = p.objective
        baseline = dispatch(p)
        return _execute(
            start,
            metadata,
            ScheduleResult,
            partial(solve_schedule, p, options, baseline),
            partial(decode_schedule, p),
            partial(check_schedule, p),
            baseline[1] if baseline else None,
        )


def _execute[P, R: Report](
    start: float,
    metadata: dict[str, Any],
    result_type: type[R],
    run: Callable[[], solvers.Outcome],
    decode: Callable[[tuple[int, ...]], P],
    audit_plan: Callable[[P, int | None], Check],
    baseline: int | None = None,
) -> R:
    def finish(**kwargs: Any) -> R:
        return result_type(
            **metadata,
            baseline_objective=baseline,
            elapsed_seconds=perf_counter() - start,
            **kwargs,
        )

    try:
        raw = run()
    except ArithmeticError as exc:
        return finish(status="VALIDATION_FAILED", reason=str(exc))
    except (RuntimeError, ValueError, OverflowError) as exc:
        return finish(status="SOLVER_ERROR", reason=str(exc))
    if raw.status == "INFEASIBLE" and baseline is not None:
        return finish(status="VALIDATION_FAILED", reason="Solver contradicts feasible baseline")
    if raw.status not in ("OPTIMAL", "FEASIBLE"):
        return finish(status=raw.status, reason=raw.reason)
    try:
        plan = decode(raw.values)
        audit = validate_evidence(raw, audit_plan(plan, raw.objective), baseline)
    except (ValueError, ArithmeticError) as exc:
        return finish(status="VALIDATION_FAILED", reason=str(exc))
    if not audit.passed:
        return finish(
            status="VALIDATION_FAILED", reason=" | ".join(audit.errors), validation_report=audit
        )
    return finish(
        status=raw.status,
        reason=raw.reason,
        plan=plan,
        validation_report=audit,
        objective_value=audit.objective,
        best_bound=raw.bound,
    )
