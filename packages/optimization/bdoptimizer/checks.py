"""Audit emitted decisions directly against the input, without compiler data."""

from collections import Counter

from .allocation import Allocation, Plan
from .core import Check


def check_allocation(p: Allocation, plan: Plan, claimed: int | None = None) -> Check:
    lanes = {x.id: x for x in p.lanes}
    shipped: Counter[str] = Counter()
    delivered: Counter[str] = Counter()
    load: Counter[str] = Counter()
    missing: Counter[str] = Counter()
    errors: list[str] = []
    seen = set()
    spent = 0
    for move in plan.shipments:
        if move.lane in seen:
            errors.append(f"Duplicate shipment on {move.lane}")
        seen.add(move.lane)
        lane = lanes.get(move.lane)
        if lane is None:
            errors.append(f"Unknown lane {move.lane}")
            continue
        if lane.capacity is not None and move.units > lane.capacity:
            errors.append(f"Lane capacity exceeded on {move.lane}")
        shipped[lane.source] += move.units
        delivered[lane.demand] += move.units
        spent += move.units * lane.unit_cost_minor
        if lane.pool is not None:
            load[lane.pool] += move.units * lane.load_per_unit
    for s in p.supplies:
        if shipped[s.id] > s.units:
            errors.append(f"Insufficient stock at {s.id}")
    for pool in p.pools:
        if load[pool.id] > pool.capacity:
            errors.append(f"Pool capacity exceeded at {pool.id}")
    if p.budget_minor is not None and spent > p.budget_minor:
        errors.append("Shipping budget exceeded")
    total = spent
    for gap in plan.shortages:
        if gap.demand in missing:
            errors.append(f"Duplicate shortage for {gap.demand}")
        missing[gap.demand] += gap.units
    for d in p.demands:
        shortage = missing.pop(d.id, 0)
        if shortage and d.shortage_penalty_minor is None:
            errors.append(f"Mandatory demand {d.id} has a shortage")
        if delivered[d.id] + shortage != d.units:
            errors.append(f"Demand balance mismatch for {d.id}")
        total += shortage * (d.shortage_penalty_minor or 0)
    errors.extend(f"Unknown demand {k}" for k in missing)
    if claimed is not None and claimed != total:
        errors.append(f"Expected objective {total}, solver reported {claimed}")
    return Check(errors=tuple(errors), objective=total)
