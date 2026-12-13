"""Planning 1.6 response envelope."""

from typing import Any, Literal

from pydantic import Field

from .core import Contract, Options, Status
from .industrial import run_industrial
from .run import Budget


class DecomposedResult(Contract):
    schema_version: Literal["1.6"] = "1.6"
    task: Literal["route_search", "decomposed_schedule"]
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

    @property
    def gap(self):
        if self.objective_value is None or self.best_bound is None:
            return None
        return (self.objective_value - self.best_bound) / max(1, self.objective_value)


def solve_decomposed(p, seconds=30.0, seed=0):
    return run_industrial(
        p, Budget(Options(time_limit_seconds=seconds, seed=seed)), result_type=DecomposedResult
    )
