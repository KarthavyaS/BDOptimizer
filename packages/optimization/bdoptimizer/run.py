"""Evidence and shared wall-clock budget for planning 1.2."""

from dataclasses import dataclass, field
from hashlib import sha256
from time import perf_counter
from typing import Any, Literal

from pydantic import Field

from .core import Contract, Options, Status


class Request(Contract):
    schema_version: Literal["1.2"]


class Result(Contract):
    schema_version: Literal["1.2"] = "1.2"
    task: Literal[
        "schedule_search", "network_inventory", "sensitivity", "frontier", "fleet", "facility"
    ]
    status: Status
    reason: str
    elapsed_seconds: float
    time_limit_seconds: float
    seed: int
    input_sha256: str
    objective_value: int | None = None
    best_bound: float | None = None
    plan: dict[str, Any] | None = None
    checked: bool = False
    evidence: dict[str, Any] = Field(default_factory=dict)


@dataclass
class Budget:
    options: Options
    start: float = field(default_factory=perf_counter)

    @property
    def deadline(self):
        return self.start + self.options.time_limit_seconds

    def left(self):
        return max(0.0, self.deadline - perf_counter())

    def finish(
        self,
        req: Request,
        status: Status,
        reason: str,
        *,
        plan=None,
        cost=None,
        bound=None,
        **details,
    ) -> Result:
        success = status in ("OPTIMAL", "FEASIBLE")
        if success != (plan is not None) or (
            cost is not None and bound is not None and bound > cost + 1e-6
        ):
            raise ArithmeticError("Inconsistent result evidence")
        if status == "OPTIMAL" and cost is not None and (bound is None or abs(cost - bound) > 1e-6):
            raise ArithmeticError("Missing proof of optimum")
        return Result(
            task=req.model_dump(include={"task"})["task"],
            status=status,
            reason=reason,
            elapsed_seconds=perf_counter() - self.start,
            time_limit_seconds=self.options.time_limit_seconds,
            seed=self.options.seed,
            input_sha256=sha256(req.model_dump_json().encode()).hexdigest(),
            plan=plan,
            checked=success,
            objective_value=cost,
            best_bound=bound,
            evidence=details,
        )
