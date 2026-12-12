"""Deterministic replenishment with shared storage and period ordering costs."""

from typing import Literal, Self

from pydantic import Field, model_validator

from .compiler import Column, Model, Row
from .core import MAX_TOTAL, Check, Contract, Id, Report, Units, unique


class Period(Contract):
    demand: Units
    receipts: Units = 0
    max_order: Units
    unit_cost_minor: Units
    setup_cost_minor: Units = 0
    holding_cost_minor: Units = 0
    safety_stock: Units = 0


class Item(Contract):
    id: Id
    initial: Units
    lead_periods: Units
    periods: tuple[Period, ...] = Field(min_length=1)


class Inventory(Contract):
    problem_type: Literal["inventory"]
    schema_version: Literal["1.0"] = "1.0"
    currency: str = Field(pattern="^[A-Z]{3}$")
    storage_capacity: Units
    items: tuple[Item, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_items(self) -> Self:
        unique([item.id for item in self.items], "item")
        if len({len(item.periods) for item in self.items}) != 1:
            raise ValueError("Items must share a planning horizon")
        maximum = sum(
            d.max_order * d.unit_cost_minor
            + d.setup_cost_minor
            + self.storage_capacity * d.holding_cost_minor
            for item in self.items
            for d in item.periods
        )
        if maximum > MAX_TOTAL or len(self.items) * self.storage_capacity > MAX_TOTAL:
            raise ValueError("Inventory model exceeds safe numeric range")
        return self


class Position(Contract):
    item: Id
    period: Units
    ordered: Units
    closing: Units


class InventoryPlan(Contract):
    positions: tuple[Position, ...]


class InventoryResult(Report):
    plan: InventoryPlan | None = None
    currency: str


def compile_inventory(p: Inventory) -> Model:
    columns = []
    rows = []
    n = len(p.items[0].periods)
    for item in p.items:
        offset = len(columns)
        for t, d in enumerate(item.periods):
            key = f"{item.id}/{t}"
            cap = d.max_order if t + item.lead_periods < n else 0
            order = len(columns)
            closing = order + 1
            active = order + 2
            columns.extend(
                [
                    Column(key + "/order", cap, d.unit_cost_minor),
                    Column(key + "/closing", p.storage_capacity, d.holding_cost_minor),
                    Column(key + "/active", int(cap > 0), d.setup_cost_minor),
                ]
            )
            rows.append(Row(key + "/max", ((order, 1), (active, -cap)), 0))
            rows.append(Row(key + "/min", ((active, 1), (order, -1)), 0))
            terms = [(closing, 1)]
            if t:
                terms.append((closing - 3, -1))
            if t >= item.lead_periods:
                terms.append((offset + 3 * (t - item.lead_periods), -1))
            rows.append(
                Row(
                    key + "/balance",
                    tuple(terms),
                    (0 if t else item.initial) + d.receipts - d.demand,
                    True,
                )
            )
            rows.append(Row(key + "/safety", ((closing, -1),), -d.safety_stock))
    for t in range(n):
        # Before consumption, all receipts and replenishments must fit simultaneously.
        space = p.storage_capacity - sum(i.periods[t].demand for i in p.items)
        rows.append(
            Row(f"storage/{t}", tuple((3 * (i * n + t) + 1, 1) for i in range(len(p.items))), space)
        )
    return Model(tuple(columns), tuple(rows))


def decode_inventory(p: Inventory, values: tuple[int, ...]) -> InventoryPlan:
    positions = []
    for item in p.items:
        for t in range(len(item.periods)):
            i = 3 * len(positions)
            ordered, closing, active = values[i : i + 3]
            if active != int(ordered > 0):
                raise ValueError("Invalid setup flag")
            positions.append(Position(item=item.id, period=t, ordered=ordered, closing=closing))
    if len(values) != 3 * len(positions):
        raise ValueError("Unexpected inventory decisions")
    return InventoryPlan(positions=tuple(positions))


def check_inventory(p: Inventory, plan: InventoryPlan, claimed: int | None = None) -> Check:
    errors = []
    records = {(r.item, r.period): r for r in plan.positions}
    if len(records) != len(plan.positions):
        errors.append("Duplicate inventory position")
    cost = 0
    n = len(p.items[0].periods)
    occupied = [0] * n
    for item in p.items:
        available = item.initial
        inbound = [0] * n
        for t, d in enumerate(item.periods):
            record = records.pop((item.id, t), None)
            if record is None:
                errors.append(f"Missing {item.id} at period {t}")
                continue
            q = record.ordered
            if q > d.max_order or (q and t + item.lead_periods >= n):
                errors.append(f"Invalid order for {item.id} at period {t}")
            elif q:
                inbound[t + item.lead_periods] += q
            available += inbound[t] + d.receipts
            occupied[t] += available
            available -= d.demand
            if available < d.safety_stock or available != record.closing:
                errors.append(f"Stock violation for {item.id} at period {t}")
            cost += (
                q * d.unit_cost_minor
                + (d.setup_cost_minor if q else 0)
                + available * d.holding_cost_minor
            )
    if records:
        errors.append("Unknown inventory positions")
    if any(level > p.storage_capacity for level in occupied):
        errors.append("Storage capacity exceeded before demand")
    if claimed is not None and cost != claimed:
        errors.append("Inventory objective mismatch")
    return Check(errors=tuple(errors), objective=cost)
