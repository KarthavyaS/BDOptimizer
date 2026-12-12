"""Deterministic cheapest-lane comparison. A failed greedy plan proves nothing."""

from .allocation import Allocation, Plan, Shipment, Shortage
from .checks import check_allocation


def greedy_cost(p: Allocation) -> int | None:
    stock = {s.id: s.units for s in p.supplies}
    demand = {d.id: d.units for d in p.demands}
    penalty = {d.id: d.shortage_penalty_minor for d in p.demands}
    pools = {x.id: x.capacity for x in p.pools}
    budget = p.budget_minor
    shipments = []
    for lane in sorted(
        p.lanes, key=lambda l: (penalty[l.demand] is not None, l.unit_cost_minor, l.id)
    ):
        price = penalty[lane.demand]
        if price is not None and price < lane.unit_cost_minor:
            continue
        units = min(stock[lane.source], demand[lane.demand])
        if lane.capacity is not None:
            units = min(units, lane.capacity)
        if lane.pool:
            units = min(units, pools[lane.pool] // lane.load_per_unit)
        if budget is not None and lane.unit_cost_minor:
            units = min(units, budget // lane.unit_cost_minor)
        if not units:
            continue
        shipments.append(Shipment(lane=lane.id, units=units))
        stock[lane.source] -= units
        demand[lane.demand] -= units
        if lane.pool:
            pools[lane.pool] -= units * lane.load_per_unit
        if budget is not None:
            budget -= units * lane.unit_cost_minor
    gaps = tuple(Shortage(demand=k, units=v) for k, v in demand.items() if v)
    check = check_allocation(p, Plan(shipments=tuple(shipments), shortages=gaps))
    return check.objective if check.passed else None
