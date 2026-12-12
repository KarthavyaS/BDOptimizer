"""Planning 1.1. Rule and objective names are allowlisted, never evaluated as code."""

from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .allocation import Allocation
from .core import MAX_TOTAL, Contract, Id, Positive, Units, unique
from .inventory import Inventory
from .routing import Routing
from .scheduling import Scheduling

BaseProblem = Annotated[
    Allocation | Scheduling | Inventory | Routing, Field(discriminator="problem_type")
]

# Units are part of the objective contract. All quantities are minimized.
OBJECTIVES = MappingProxyType(
    {
        "allocation": MappingProxyType(
            {"total_cost": "minor", "shipping_cost": "minor", "shortage_units": "units"}
        ),
        "inventory": MappingProxyType(
            {
                "total_cost": "minor",
                "holding_cost": "minor",
                "orders": "count",
                "closing_units": "unit-periods",
            }
        ),
        "routing": MappingProxyType({"travel_minutes": "minutes", "vehicles_used": "count"}),
        "scheduling": MappingProxyType(
            {
                "makespan": "minutes",
                "weighted_tardiness": "weighted minutes",
                "late_jobs": "count",
                "completion_sum": "minutes",
                "setup_minutes": "minutes",
            }
        ),
    }
)


class Relaxation(Contract):
    max_increase: Positive
    cost_per_unit: Positive


class Limit(Contract):
    type: Literal["metric_limit"]
    id: Id
    metric: Id
    maximum: int = Field(strict=True, ge=0, le=MAX_TOTAL)
    relaxation: Relaxation | None = None


class Changeover(Contract):
    type: Literal["changeover"]
    id: Id
    machine: Id
    before: Id
    after: Id
    minutes: Positive


class Use(Contract):
    operation: Id
    units: Positive


class Absence(Contract):
    start: Units
    end: Positive
    units: Positive


class Workforce(Contract):
    type: Literal["workforce"]
    id: Id
    capacity: Positive
    usage: tuple[Use, ...] = Field(min_length=1)
    absences: tuple[Absence, ...] = ()


class Receipt(Contract):
    at: Units
    units: Positive


class Material(Contract):
    type: Literal["material"]
    id: Id
    initial: Units
    receipts: tuple[Receipt, ...] = ()
    usage: tuple[Use, ...] = Field(min_length=1)


Rule = Annotated[Limit | Changeover | Workforce | Material, Field(discriminator="type")]
CONSTRAINTS = MappingProxyType(
    {"metric_limit": Limit, "changeover": Changeover, "workforce": Workforce, "material": Material}
)


class PlanningSpec(Contract):
    schema_version: Literal["1.1"]
    problem: BaseProblem
    objectives: tuple[Id, ...] = Field(min_length=1)
    constraints: tuple[Rule, ...] = ()
    mode: Literal["lexicographic", "pareto"] = "lexicographic"
    max_points: Positive | None = None
    propose_relaxation: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def validate_policy(self) -> Self:
        p = self.problem
        unique(list(self.objectives), "objective")
        unique([r.id for r in self.constraints], "constraint")
        if self.mode == "pareto" and len(self.objectives) != 2:
            raise ValueError("Pareto enumeration requires two distinct integer objectives")
        if self.max_points is not None and self.mode != "pareto":
            raise ValueError("max_points applies only to Pareto enumeration")
        names = set(self.objectives)
        transitions = set()
        exposure = 0
        machines = (
            {op.id: {c.machine for c in op.choices} for j in p.jobs for op in j.operations}
            if isinstance(p, Scheduling)
            else {}
        )
        for rule in self.constraints:
            if rule.type not in CONSTRAINTS:
                raise ValueError("Unsupported rule")
            if isinstance(rule, Limit):
                names.add(rule.metric)
                if rule.relaxation:
                    exposure += rule.relaxation.max_increase * rule.relaxation.cost_per_unit
                continue
            if not isinstance(p, Scheduling):
                raise ValueError(f"{rule.type} requires scheduling")  # noqa: TRY004
            if isinstance(rule, Changeover):
                key = (rule.machine, rule.before, rule.after)
                if (
                    key in transitions
                    or rule.before == rule.after
                    or any(rule.machine not in machines.get(op, set()) for op in key[1:])
                ):
                    raise ValueError(f"Duplicate or invalid transition {rule.id}")
                transitions.add(key)
                continue
            unique([u.operation for u in rule.usage], "usage")
            if any(u.operation not in machines for u in rule.usage):
                raise ValueError(f"Unknown operation in {rule.id}")
            if isinstance(rule, Material):
                if any(r.at > p.horizon for r in rule.receipts):
                    raise ValueError("Receipt after horizon")
            else:
                events = sorted(
                    (t, delta)
                    for a in rule.absences
                    for t, delta in [(a.start, a.units), (a.end, -a.units)]
                )
                if any(not a.start < a.end <= p.horizon for a in rule.absences):
                    raise ValueError("Invalid absence window")
                unavailable = 0
                for _, delta in events:
                    unavailable += delta
                    if unavailable > rule.capacity:
                        raise ValueError("Absences exceed workforce capacity")
        if self.propose_relaxation and not exposure:
            raise ValueError("Repair requires explicitly priced relaxable limits")
        if exposure > MAX_TOTAL:
            raise ValueError("Relaxation cost exceeds safe range")
        unsupported = names - set(OBJECTIVES[p.problem_type])
        if unsupported:
            raise ValueError(f"Unsupported objectives for {p.problem_type}: {sorted(unsupported)}")
        return self
