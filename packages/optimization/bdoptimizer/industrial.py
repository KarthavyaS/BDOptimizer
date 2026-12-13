"""Common execution and evidence for the planning 1.3 models."""

from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from ortools.sat.python import cp_model as cp
from pydantic import Field

from .advanced import _search
from .core import MAX_TOTAL, Contract, Status, integral
from .run import Budget


def require(valid: bool, message: str):
    if not valid:
        raise ArithmeticError(message)


def safe(total: int):
    if total > MAX_TOTAL:
        raise ValueError("Rescale the model to keep integer arithmetic exact")


class Case(Contract):
    schema_version: Literal["1.3"]


class IndustrialResult(Contract):
    schema_version: Literal["1.3"] = "1.3"
    task: Literal["large_schedule", "pickup_delivery", "stock_network", "roster", "recourse"]
    status: Status
    reason: str
    elapsed_seconds: float
    time_limit_seconds: float
    seed: int
    input_sha256: str
    objective_value: int | None = None
    best_bound: int | None = None
    plan: dict[str, Any] | None = None
    checked: bool = False
    evidence: dict[str, Any] = Field(default_factory=dict)


@dataclass
class Solution:
    status: Status
    plan: Contract | None = None
    cost: int | None = None
    bound: int | None = None
    details: dict[str, Any] = field(default_factory=dict)
    reason: str = ""


def minimize(m: cp.CpModel, objective, clock: Budget, decode):
    m.minimize(objective)
    s, status = _search(m, clock.options, clock.deadline)
    if status == cp.INFEASIBLE:
        return Solution("INFEASIBLE", reason="CP-SAT proved infeasibility")
    if status == cp.UNKNOWN:
        return Solution("UNKNOWN", reason="Budget exhausted")
    cost = integral(s.objective_value)
    return Solution(
        "OPTIMAL" if status == cp.OPTIMAL else "FEASIBLE",
        decode(s),
        cost,
        integral(s.best_objective_bound),
        {"backend": "CP-SAT"},
    )


def digest(p: Contract):
    return sha256(p.model_dump_json().encode()).hexdigest()


def run_industrial(
    p, clock: Budget, memory: Path | None = None, *, result_type: type[Any] = IndustrialResult
):
    fingerprint = digest(p)
    try:
        if not clock.left():
            solution = Solution("UNKNOWN", reason="Budget exhausted")
        else:
            solution = p.optimize(clock, memory) if memory is not None else p.optimize(clock)
        success = solution.status in ("OPTIMAL", "FEASIBLE")
        require(success == (solution.plan is not None), "Missing or unexpected plan")
        if solution.plan is not None:
            cost = p.audit(solution.plan)
            require(cost == solution.cost, "Independent objective mismatch")
            require(solution.bound is None or solution.bound <= cost, "Invalid lower bound")
            if solution.status == "OPTIMAL":
                require(cost == solution.bound, "Open optimality gap")
            solution.details["audit"] = "feasibility and objective replay"
            if p.schema_version in ("1.4", "1.5", "1.6") and solution.bound is not None:
                solution.details["relative_gap"] = (cost - solution.bound) / max(1, cost)
                solution.details["absolute_gap"] = cost - solution.bound
    except ArithmeticError as exc:
        solution = Solution("VALIDATION_FAILED", reason=str(exc))
    except (RuntimeError, OverflowError) as exc:
        solution = Solution("SOLVER_ERROR", reason=str(exc))
    return result_type(
        task=p.task,
        status=solution.status,
        reason=solution.reason or solution.status,
        seed=clock.options.seed,
        time_limit_seconds=clock.options.time_limit_seconds,
        elapsed_seconds=perf_counter() - clock.start,
        input_sha256=fingerprint,
        objective_value=solution.cost,
        best_bound=solution.bound,
        plan=solution.plan.model_dump(mode="json") if solution.plan is not None else None,
        checked=solution.plan is not None,
        evidence=solution.details,
    )
