"""Multi-echelon stock allocation with shared space and freight capacity."""

from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import Contract, Id, Positive, Units, unique
from .industrial import Case, minimize, require, safe
from .run import Budget


class Product(Contract):
    id: Id
    volume: Positive = 1


class Item(Contract):
    product: Id
    demand: tuple[Units, ...] = Field(min_length=1)
    initial: Units = 0
    safety: Units = 0
    order_limit: Units = 0
    price: Units = 0
    holding: Units = 0
    lead: Units = 0


class Location(Contract):
    id: Id
    capacity: Positive
    items: tuple[Item, ...] = Field(min_length=1)


class Lane(Contract):
    id: Id
    source: Id
    destination: Id
    capacity: Positive
    lead: Positive
    unit_cost: Units


class StockPlan(Contract):
    orders: dict[str, dict[str, tuple[Units, ...]]]
    closing: dict[str, dict[str, tuple[Units, ...]]]
    shipments: dict[str, dict[str, tuple[Units, ...]]]


class StockNetwork(Case):
    task: Literal["stock_network"]
    products: tuple[Product, ...] = Field(min_length=1)
    nodes: tuple[Location, ...] = Field(min_length=1)
    links: tuple[Lane, ...] = ()

    @model_validator(mode="after")
    def validate_network(self) -> Self:
        unique([s.id for s in self.products], "SKU")
        unique([s.id for s in self.nodes], "node")
        unique([a.id for a in self.links], "link")
        ids = {n.id for n in self.nodes}
        v = {s.id: s.volume for s in self.products}
        h = len(self.nodes[0].items[0].demand)
        total = 0
        for node in self.nodes:
            unique([item.product for item in node.items], "node SKU")
            if {i.product for i in node.items} != set(v) or any(
                len(i.demand) != h for i in node.items
            ):
                raise ValueError("Every node needs one series for each SKU over the same horizon")
            if sum(i.initial * v[i.product] for i in node.items) > node.capacity:
                raise ValueError("Initial stock exceeds storage")
            total += sum(
                i.price * min(i.order_limit, node.capacity // v[i.product])
                + i.holding * (node.capacity // v[i.product])
                for i in node.items
            )
        for a in self.links:
            if a.source == a.destination or {a.source, a.destination} - ids:
                raise ValueError("Invalid endpoints")
            total += sum(a.unit_cost * (a.capacity // size) for size in v.values())
        safe(h * total)
        safe((sum(n.capacity for n in self.nodes) + sum(a.capacity for a in self.links)) * len(v))
        return self

    def optimize(self, clock: Budget):
        m = cp.CpModel()
        cost, _, _, decode = self.compile_into(m)
        return minimize(m, cost, clock, decode)

    def compile_into(self, m: cp.CpModel):
        h = len(self.nodes[0].items[0].demand)
        volumes = {s.id: s.volume for s in self.products}
        costs = []

        def series(limit, lead, price):
            row = [m.new_int_var(0, limit if t + lead < h else 0, "units") for t in range(h)]
            costs.extend(x * price for x in row)
            return row

        shipments = {}
        for a in self.links:
            moves = {k: series(a.capacity // v, a.lead, a.unit_cost) for k, v in volumes.items()}
            shipments[a.id] = moves
            for t in range(h):
                m.add(sum(moves[k][t] * v for k, v in volumes.items()) <= a.capacity)
        orders = {}
        closing = {}
        for n in self.nodes:
            buys = {}
            stock = {}
            space = [[] for _ in range(h)]
            incoming = [a for a in self.links if a.destination == n.id]
            outbound = [a for a in self.links if a.source == n.id]
            for i in n.items:
                k = i.product
                upper = n.capacity // volumes[k]
                buys[k] = series(min(upper, i.order_limit), i.lead, i.price)
                stock[k] = series(upper, 0, i.holding)
                for t, d in enumerate(i.demand):
                    pre = i.initial if t == 0 else stock[k][t - 1]
                    if t >= i.lead:
                        pre = pre + buys[k][t - i.lead]
                    pre = pre + sum(shipments[a.id][k][t - a.lead] for a in incoming if t >= a.lead)
                    space[t].append(pre * volumes[k])
                    m.add(stock[k][t] == pre - d - sum(shipments[a.id][k][t] for a in outbound))
                    m.add(stock[k][t] >= i.safety)
            for row in space:
                m.add(sum(row) <= n.capacity)
            orders[n.id] = buys
            closing[n.id] = stock

        def decode(s):
            def read(table):
                return {
                    node: {key: tuple(s.value(x) for x in row) for key, row in items.items()}
                    for node, items in table.items()
                }

            return StockPlan(orders=read(orders), closing=read(closing), shipments=read(shipments))

        return sum(costs), orders, shipments, decode

    def audit(self, plan: StockPlan):
        # Forward simulation maintains an explicit queue of future arrivals.
        from collections import Counter

        h = len(self.nodes[0].items[0].demand)
        volumes = {s.id: s.volume for s in self.products}
        nodes = {n.id for n in self.nodes}
        for table, ids in (
            (plan.orders, nodes),
            (plan.closing, nodes),
            (plan.shipments, {a.id for a in self.links}),
        ):
            require(set(table) == ids, "Missing or extra ledger")
            for row in table.values():
                require(
                    set(row) == set(volumes) and all(len(seq) == h for seq in row.values()),
                    "Ledger shape",
                )
        balances = {(n.id, i.product): i.initial for n in self.nodes for i in n.items}
        arrivals = Counter()
        cost = 0
        for t in range(h):
            for n in self.nodes:
                for item in n.items:
                    k = item.product
                    q = plan.orders[n.id][k][t]
                    require(
                        q <= item.order_limit and (not q or t + item.lead < h),
                        "Purchase limit or horizon",
                    )
                    arrivals[t + item.lead, n.id, k] += q
                    cost += q * item.price
            for n in self.nodes:
                used = 0
                for k, v in volumes.items():
                    balances[n.id, k] += arrivals[t, n.id, k]
                    used += balances[n.id, k] * v
                require(used <= n.capacity, "Shared storage exceeded")
            for a in self.links:
                load = 0
                for k, v in volumes.items():
                    q = plan.shipments[a.id][k][t]
                    require(not q or t + a.lead < h, "Dispatch beyond horizon")
                    load += q * v
                    balances[a.source, k] -= q
                    arrivals[t + a.lead, a.destination, k] += q
                    cost += a.unit_cost * q
                require(load <= a.capacity, "Freight volume exceeded")
            for n in self.nodes:
                for i in n.items:
                    balances[n.id, i.product] -= i.demand[t]
                    left = balances[n.id, i.product]
                    require(
                        left == plan.closing[n.id][i.product][t] and left >= i.safety,
                        "Unbalanced or unsafe stock",
                    )
                    cost += left * i.holding
        return cost
