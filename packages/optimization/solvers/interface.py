import sys
from pathlib import Path
from typing import Any, Protocol

_OPT_DIR = Path(__file__).resolve().parents[1]
if str(_OPT_DIR) not in sys.path:
    sys.path.insert(0, str(_OPT_DIR))

from bdoptimizer.engine import OptimizationEngine as NativeOptimizationEngine  # noqa: E402
from bdoptimizer.scheduling import ScheduleResult  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from packages.optimization.validation.contracts import (
    OptimizationRequest,
    OptimizationResponse,
    SolverStatus,
    optimization_request_to_engine_problem,
)


class OptimizationEngine(Protocol):
    """
    Port interface between the Planning Coordinator and an optimization solver.
    """

    def solve(self, request: OptimizationRequest) -> OptimizationResponse:
        ...


class UnimplementedOptimizationEngine:
    """
    Explicit placeholder adapter for contract testing without invoking a solver.
    """

    def solve(self, request: OptimizationRequest) -> OptimizationResponse:
        return OptimizationResponse(
            problem_type=request.problem_type,
            status="not_implemented",
            objective_name=request.objective,
            objective_value=None,
            solution=None,
            error_message=(
                f"Optimization solver for problem_type='{request.problem_type}' "
                "was bypassed via UnimplementedOptimizationEngine."
            ),
            solver_metadata={
                "engine_implemented": False,
                "expected_interface": "packages.optimization.solvers.interface.OptimizationEngine.solve",
            },
        )


_STATUS_MAP: dict[str, SolverStatus] = {
    "OPTIMAL": "optimal",
    "FEASIBLE": "feasible",
    "INFEASIBLE": "infeasible",
    "VALIDATION_FAILED": "invalid_input",
    "SOLVER_ERROR": "error",
    "UNKNOWN": "error",
}


class BDOptimizerEngineAdapter:
    """Adapter bridging OptimizationRequest/Response to bdoptimizer-engine v0.5.0."""

    def __init__(
        self,
        *,
        solver: str | None = None,
        time_limit_seconds: float = 30.0,
        seed: int = 0,
    ) -> None:
        self._solver = solver
        self._time_limit_seconds = time_limit_seconds
        self._seed = seed
        self._engine = NativeOptimizationEngine()

    def solve(self, request: OptimizationRequest) -> OptimizationResponse:
        try:
            problem, op_id_map = optimization_request_to_engine_problem(request)
        except (ValueError, ValidationError) as exc:
            return OptimizationResponse(
                problem_type=request.problem_type,
                status="invalid_input",
                objective_name=request.objective,
                error_message=str(exc),
                solver_metadata={"engine": "bdoptimizer", "stage": "adapter_validation"},
            )

        solver = self._solver
        if solver is None:
            solver = "cp_sat" if request.problem_type in ("scheduling", "routing") else "highs"

        result = self._engine.solve(
            problem,
            solver=solver,
            time_limit_seconds=self._time_limit_seconds,
            seed=self._seed,
        )

        mapped_status = _STATUS_MAP.get(result.status, "error")
        objective_name = getattr(result, "objective", None) or request.objective
        objective_value = (
            float(result.objective_value) if result.objective_value is not None else None
        )

        solution: dict[str, Any] | None = None
        plan = getattr(result, "plan", None)
        if plan is not None:
            if isinstance(result, ScheduleResult):
                assignments = []
                makespan = 0
                for a in plan.assignments:
                    if a.operation in op_id_map:
                        job_id, op_id = op_id_map[a.operation]
                    elif ":" in a.operation:
                        job_id, op_id = a.operation.split(":", 1)
                    else:
                        job_id, op_id = "", a.operation
                    makespan = max(makespan, a.end)
                    assignments.append(
                        {
                            "job_id": job_id,
                            "operation_id": op_id,
                            "machine_id": a.machine,
                            "start": a.start,
                            "end": a.end,
                        }
                    )
                solution = {
                    "makespan": makespan,
                    "assignments": assignments,
                }
            else:
                solution = plan.model_dump(mode="json")

        infeasibility_reasons: list[str] = []
        error_message: str | None = None
        if mapped_status == "infeasible":
            infeasibility_reasons = [result.reason] if result.reason else ["Problem is infeasible."]
        elif mapped_status in ("invalid_input", "error"):
            error_message = result.reason or f"Solver ended with status {result.status}."

        validation_report = (
            result.validation_report.model_dump(mode="json")
            if getattr(result, "validation_report", None) is not None
            else None
        )

        return OptimizationResponse(
            problem_type=request.problem_type,
            status=mapped_status,
            objective_name=objective_name,
            objective_value=objective_value,
            solution=solution,
            infeasibility_reasons=infeasibility_reasons,
            error_message=error_message,
            solver_metadata={
                "engine": "bdoptimizer",
                "solver": result.solver,
                "native_status": result.status,
                "reason": result.reason,
                "elapsed_seconds": result.elapsed_seconds,
                "best_bound": result.best_bound,
                "baseline_objective": result.baseline_objective,
                "input_sha256": result.input_sha256,
                "validation_report": validation_report,
                "extracted_rules_count": len(request.extracted_rules),
            },
        )
