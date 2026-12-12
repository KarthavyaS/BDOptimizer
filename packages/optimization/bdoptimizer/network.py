"""Time-expanded, single-product inventory with lead times and paid emergency supply."""

from collections import defaultdict
from typing import Literal, Self

from pydantic import Field, model_validator

from .compiler import Column, Model, Row
from .core import MAX_TOTAL, Contract, Id, Positive, Units, unique
from .run import Budget, Request
from .solvers import solve_model


class Node(Contract):
    id: Id
    initial: Units = 0
    capacity: Positive
    holding: Units = 0
    demand: tuple[Units, ...] = Field(min_length=1)
    order_limit: Units = 0
    price: Units = 0
    emergency_price: Positive | None = None


class Transfer(Contract):
    id: Id
    source: Id
    destination: Id
    lead: Positive
    capacity: Positive
    cost: Units


class Network(Request):
    task: Literal["network_inventory"]
    method: Literal["highs", "cp_sat", "hybrid"] = "hybrid"
    nodes: tuple[Node, ...] = Field(min_length=1)
    links: tuple[Transfer, ...] = ()

    @model_validator(mode="after")
    def valid(self) -> Self:
        ids = [n.id for n in self.nodes]
        unique(ids, "node")
        unique([a.id for a in self.links], "link")
        if any(
            n.initial > n.capacity or len(n.demand) != len(self.nodes[0].demand) for n in self.nodes
        ):
            raise ValueError("Check node capacity and common horizon")
        if any(
            a.source == a.destination or a.source not in ids or a.destination not in ids
            for a in self.links
        ):
            raise ValueError("Invalid transfer endpoints")
        return self


def compile_network(p: Network):
    columns = []
    rows = []
    flow = defaultdict(list)
    incoming = defaultdict(list)
    h = len(p.nodes[0].demand)

    def var(name, cap, cost):
        columns.append(Column(name, cap, cost))
        return len(columns) - 1

    for a in p.links:
        for t in range(h - a.lead):
            k = var("transfer", a.capacity, a.cost)
            flow[a.source, t].append((k, -1))
            incoming[a.destination, t + a.lead].append((k, 1))
    for n in p.nodes:
        last = None
        for t, d in enumerate(n.demand):
            opening = 0 if t else n.initial
            receipts = incoming[n.id, t]
            if last is not None:
                receipts.append((last, 1))
            receipts.append((var("order", n.order_limit, n.price), 1))
            receipts.append(
                (
                    var(
                        "emergency", n.capacity if n.emergency_price else 0, n.emergency_price or 0
                    ),
                    1,
                )
            )
            last = var("stock", n.capacity, n.holding)
            rows.append(Row("storage", tuple(receipts), n.capacity - opening))
            rows.append(
                Row("balance", tuple(receipts + flow[n.id, t] + [(last, -1)]), d - opening, True)
            )
    if sum(c.upper * c.cost for c in columns) > MAX_TOTAL:
        raise ValueError("Unsafe network objective")
    return Model(tuple(columns), tuple(rows))


def ledger(p: Network, values: tuple[int, ...]):
    # Replay dispatches and receipts independently from the sparse equations.
    data = iter(values)
    h = len(p.nodes[0].demand)
    moves = {}
    arrivals = defaultdict(int)
    sent = defaultdict(int)
    cost = 0
    for a in p.links:
        quantities = []
        for t in range(h):
            q = next(data) if t + a.lead < h else 0
            if not 0 <= q <= a.capacity:
                raise ArithmeticError("Lane limit exceeded")
            sent[a.source, t] += q
            arrivals[a.destination, t + a.lead] += q
            quantities.append(q)
            cost += a.cost * q
        moves[a.id] = quantities
    records = {}
    for n in p.nodes:
        stock = n.initial
        records[n.id] = []
        for t, d in enumerate(n.demand):
            order, emergency, closing = next(data), next(data), next(data)
            stock += arrivals[n.id, t] + order + emergency
            if (
                stock > n.capacity
                or not 0 <= order <= n.order_limit
                or emergency < 0
                or (emergency and not n.emergency_price)
            ):
                raise ArithmeticError("Invalid receipts")
            stock -= sent[n.id, t] + d
            if stock != closing or stock < 0:
                raise ArithmeticError("Invalid inventory balance")
            cost += order * n.price + stock * n.holding + emergency * (n.emergency_price or 0)
            records[n.id].append({"order": order, "emergency": emergency, "closing": closing})
    return {"transfers": moves, "inventory": records}, cost


def solve_network(p: Network, clock: Budget):
    model = compile_network(p)
    stages = ["cp_sat", "highs"] if p.method == "hybrid" else [p.method]
    trace = []
    plan = best = None
    bound = 0
    for stage in stages:
        seconds = clock.left() * (0.25 if stage == "cp_sat" and p.method == "hybrid" else 1)
        if seconds <= 0:
            break
        r = solve_model(
            model, clock.options.model_copy(update={"solver": stage, "time_limit_seconds": seconds})
        )
        trace.append({"backend": stage, "status": r.status, "cost": r.objective, "bound": r.bound})
        if r.status == "INFEASIBLE":
            if plan:
                raise ArithmeticError("Solvers disagree on feasibility")
            return clock.finish(p, r.status, r.reason, trace=trace)
        if r.status == "SOLVER_ERROR" and len(stages) == 1:
            return clock.finish(p, r.status, r.reason, trace=trace)
        if r.values:
            candidate, cost = ledger(p, r.values)
            if cost != r.objective:
                raise ArithmeticError("Inventory cost mismatch")
            if best is None or cost < best:
                best, plan = cost, candidate
            bound = max(bound, r.bound or 0)
            if len(stages) > 1 and stage == "cp_sat":
                cutoff = Row(
                    "incumbent",
                    tuple((i, c.cost) for i, c in enumerate(model.columns) if c.cost),
                    best,
                )
                model = Model(model.columns, (*model.rows, cutoff))
    return clock.finish(
        p,
        "OPTIMAL" if best == bound else "FEASIBLE" if plan else "UNKNOWN",
        "Inventory search",
        plan=plan,
        cost=best,
        bound=bound,
        trace=trace,
    )
