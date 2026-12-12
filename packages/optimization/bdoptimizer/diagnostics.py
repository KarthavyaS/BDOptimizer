"""Bounds on mandatory demand. These checks cannot establish feasibility."""

from collections import Counter

from .allocation import Allocation


def precheck(p: Allocation) -> tuple[str, ...]:
    stock = Counter()
    required = Counter()
    incoming = Counter()
    cheapest = {}
    available = {}
    for s in p.supplies:
        stock[s.product] += s.units
        available[s.id] = s.units
    for l in p.lanes:
        limit = available[l.source]
        if l.capacity is not None:
            limit = min(limit, l.capacity)
        if limit:
            incoming[l.demand] += limit
            cheapest[l.demand] = min(cheapest.get(l.demand, l.unit_cost_minor), l.unit_cost_minor)
    reasons = []
    minimum = 0
    for d in p.demands:
        if d.shortage_penalty_minor is not None:
            continue
        required[d.product] += d.units
        minimum += d.units * cheapest.get(d.id, 0)
        if incoming[d.id] < d.units:
            reasons.append(
                f"{d.id} needs {d.units} units, incoming lanes can supply at most {incoming[d.id]}"
            )
    for product, total in required.items():
        if stock[product] < total:
            reasons.append(f"{product} stock shortfall of {total - stock[product]} units")
    if p.budget_minor is not None and minimum > p.budget_minor:
        reasons.append(
            f"Shipping requires at least {minimum} minor units, budget is {p.budget_minor}"
        )
    return tuple(reasons)
