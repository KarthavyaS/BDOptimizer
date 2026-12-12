"""Contracts common to all optimization models."""

from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

Id = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128, pattern=r"^\S+$")]
Units = Annotated[int, Field(strict=True, ge=0, le=10**9)]
Positive = Annotated[int, Field(strict=True, gt=0, le=10**9)]
Backend = Literal["highs", "cp_sat"]
Status = Literal[
    "OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "SOLVER_ERROR", "VALIDATION_FAILED"
]

# Keep integer coefficients, bounds and objective sums exactly representable as doubles.
MAX_TOTAL = 2**50


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, allow_inf_nan=False, revalidate_instances="always"
    )


class Options(Contract):
    solver: Backend = "highs"
    time_limit_seconds: float = Field(default=30.0, strict=True, gt=0, le=86400)
    seed: int = Field(default=0, strict=True, ge=0, le=2**31 - 1)


class Check(Contract):
    errors: tuple[str, ...]
    objective: int

    @computed_field
    @property
    def passed(self) -> bool:
        return not self.errors


class Report(Contract):
    status: Status
    solver: str
    input_sha256: str
    options: Options
    elapsed_seconds: float
    reason: str
    objective_value: int | None = None
    best_bound: float | None = None
    validation_report: Check | None = None
    baseline_objective: int | None = None

    @computed_field
    @property
    def optimality_gap(self) -> float | None:
        if self.best_bound is None or self.objective_value is None:
            return None
        return (self.objective_value - self.best_bound) / max(1, abs(self.objective_value))

    @computed_field
    @property
    def baseline_improvement_percent(self) -> float | None:
        if not self.baseline_objective or self.objective_value is None:
            return None
        return 100 * (self.baseline_objective - self.objective_value) / self.baseline_objective


def integral(value: float) -> int:
    if not isfinite(value) or abs(round(value) - value) > 1e-6:
        raise ArithmeticError(f"Expected integral decision, got {value}")
    return round(value)


def unique(ids: list[str], label: str) -> None:
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate {label} ID")
