"""Compile allocation rules once into sparse integer rows for both backends."""

from collections import defaultdict
from dataclasses import dataclass

from .allocation import Allocation, Plan, Shipment, Shortage


@dataclass(frozen=True)
class Column:
    key: str
    upper: int
    cost: int
    shortage: bool = False


@dataclass(frozen=True)
class Row:
    label: str
    terms: tuple[tuple[int, int], ...]
    limit: int
    equality: bool = False


@dataclass(frozen=True)
class Model:
    columns: tuple[Column, ...]
    rows: tuple[Row, ...]

    def decode(self, values: tuple[int, ...]) -> Plan:
        shipments = []
        shortages = []
        for c, value in zip(self.columns, values, strict=True):
            if value < 0 or value > c.upper:
                raise ArithmeticError(f"Out-of-bounds decision on {c.key}")
            if value and c.shortage:
                shortages.append(Shortage(demand=c.key, units=value))
            elif value:
                shipments.append(Shipment(lane=c.key, units=value))
        return Plan(shipments=tuple(shipments), shortages=tuple(shortages))


def compile_allocation(p: Allocation) -> Model:
    supply = {s.id: s.units for s in p.supplies}
    demand = {d.id: d.units for d in p.demands}
    columns: list[Column] = []
    rows: list[Row] = []
    terms: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
    for lane in p.lanes:
        upper = min(supply[lane.source], demand[lane.demand])
        if lane.capacity is not None:
            upper = min(upper, lane.capacity)
        if upper == 0:
            continue
        i = len(columns)
        columns.append(Column(lane.id, upper, lane.unit_cost_minor))
        terms["stock", lane.source].append((i, 1))
        terms["demand", lane.demand].append((i, 1))
        if lane.pool is not None:
            terms["pool", lane.pool].append((i, lane.load_per_unit))
        if lane.unit_cost_minor:
            terms["budget", ""].append((i, lane.unit_cost_minor))
    for d in p.demands:
        if d.shortage_penalty_minor is not None and d.units:
            terms["demand", d.id].append((len(columns), 1))
            columns.append(Column(d.id, d.units, d.shortage_penalty_minor, True))
        rows.append(Row(f"demand/{d.id}", tuple(terms["demand", d.id]), d.units, True))
    for s in p.supplies:
        rows.append(Row(f"stock/{s.id}", tuple(terms["stock", s.id]), s.units))
    for pool in p.pools:
        rows.append(Row(f"pool/{pool.id}", tuple(terms["pool", pool.id]), pool.capacity))
    if p.budget_minor is not None:
        rows.append(Row("budget", tuple(terms["budget", ""]), p.budget_minor))
    return Model(tuple(columns), tuple(rows))
