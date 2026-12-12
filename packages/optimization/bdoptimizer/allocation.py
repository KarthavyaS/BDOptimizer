"""Single-period integer transportation, with explicit permitted lanes."""

from typing import Literal, Self

from pydantic import Field, model_validator

from .core import MAX_TOTAL, Contract, Id, Positive, Report, Units, unique


class Stock(Contract):
    id: Id
    product: Id
    units: Units


class Demand(Stock):
    # Absence means mandatory. An explicit zero permits free unserved units.
    shortage_penalty_minor: Units | None = None


class Pool(Contract):
    id: Id
    capacity: Units


class Lane(Contract):
    id: Id
    source: Id
    demand: Id
    unit_cost_minor: Units
    capacity: Units | None = None
    pool: Id | None = None
    load_per_unit: Positive = 1


class Allocation(Contract):
    schema_version: Literal["1.0"] = "1.0"
    problem_type: Literal["allocation"]
    currency: str = Field(pattern="^[A-Z]{3}$")
    supplies: tuple[Stock, ...] = Field(min_length=1)
    demands: tuple[Demand, ...] = Field(min_length=1)
    lanes: tuple[Lane, ...]
    pools: tuple[Pool, ...] = ()
    budget_minor: int | None = Field(default=None, strict=True, ge=0, le=MAX_TOTAL)

    @model_validator(mode="after")
    def check_references(self) -> Self:
        unique([x.id for x in self.supplies], "supply")
        unique([x.id for x in self.demands], "demand")
        unique([x.id for x in self.lanes], "lane")
        unique([x.id for x in self.pools], "pool")
        supply = {x.id: x for x in self.supplies}
        demand = {x.id: x for x in self.demands}
        pools = {x.id for x in self.pools}
        cost = sum(d.units * (d.shortage_penalty_minor or 0) for d in self.demands)
        load = 0
        for lane in self.lanes:
            if lane.source not in supply or lane.demand not in demand:
                raise ValueError(f"Unknown endpoint on {lane.id}")
            s, d = supply[lane.source], demand[lane.demand]
            if s.product != d.product:
                raise ValueError(f"Product mismatch on {lane.id}")
            if lane.pool is not None and lane.pool not in pools:
                raise ValueError(f"Unknown pool on {lane.id}")
            if lane.pool is None and lane.load_per_unit != 1:
                raise ValueError(f"Load without a pool on {lane.id}")
            maximum = min(s.units, d.units, lane.capacity if lane.capacity is not None else d.units)
            cost += maximum * lane.unit_cost_minor
            load += maximum * lane.load_per_unit
        if max(cost, load, sum(d.units for d in self.demands)) > MAX_TOTAL:
            raise ValueError("Aggregate model exceeds safe numeric range. Rescale units.")
        return self


class Shipment(Contract):
    lane: Id
    units: Positive


class Shortage(Contract):
    demand: Id
    units: Positive


class Plan(Contract):
    shipments: tuple[Shipment, ...] = ()
    shortages: tuple[Shortage, ...] = ()


class AllocationResult(Report):
    currency: str
    plan: Plan | None = None
