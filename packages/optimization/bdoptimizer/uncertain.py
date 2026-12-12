"""Two-stage inventory under correlated multi-SKU demand scenarios."""

from typing import Annotated, Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import Contract, Id, Positive, Units, unique
from .industrial import minimize, require, safe
from .run import Budget
from .stock import StockNetwork, StockPlan


class DemandPath(Contract):
    id: Id
    weight: Positive = 1
    demand: dict[Id, dict[Id, tuple[Units, ...]]]


class StockPolicy(Contract):
    paths: dict[Id, StockPlan]
    costs: dict[Id, Annotated[int, Field(strict=True, ge=0)]]


class StochasticStock(Contract):
    schema_version: Literal["1.4"]
    task: Literal["stochastic_stock"]
    network: StockNetwork
    reveal: Positive
    paths: tuple[DemandPath, ...] = Field(min_length=2)
    criterion: Literal["expected", "worst_case"] = "expected"

    def scenario(self, path: DemandPath):
        net = self.network.model_dump()
        for node in net["nodes"]:
            for item in node["items"]:
                item["demand"] = path.demand[node["id"]][item["product"]]
        return StockNetwork.model_validate(net)

    @model_validator(mode="after")
    def valid(self) -> Self:
        unique([s.id for s in self.paths], "scenario")
        n = self.network
        h = len(n.nodes[0].items[0].demand)
        if self.reveal > h:
            raise ValueError("Reveal after horizon")
        sizes = {k.id: k.volume for k in n.products}
        for path in self.paths:
            if set(path.demand) != {x.id for x in n.nodes} or any(
                set(row) != set(sizes) or any(len(items) != h for items in row.values())
                for row in path.demand.values()
            ):
                raise ValueError("Each scenario must cover all locations, products and periods")
            for node in n.nodes:
                for item in node.items:
                    # Demand is realized after each period's decisions. All earlier observations agree.
                    if (
                        path.demand[node.id][item.product][: self.reveal - 1]
                        != item.demand[: self.reveal - 1]
                    ):
                        raise ValueError("Demand diverges before the last committed period")
        safe(self.maximum() * sum(s.weight for s in self.paths))
        return self

    def maximum(self):
        n = self.network
        sizes = {k.id: k.volume for k in n.products}
        return len(n.nodes[0].items[0].demand) * (
            sum(
                (x.capacity // sizes[i.product]) * (i.price + i.holding)
                for x in n.nodes
                for i in x.items
            )
            + sum(a.capacity // v * a.unit_cost for a in n.links for v in sizes.values())
        )

    def denominator(self):
        return sum(s.weight for s in self.paths) if self.criterion == "expected" else 1

    def optimize(self, clock: Budget):
        m = cp.CpModel()
        blocks = {s.id: self.scenario(s).compile_into(m) for s in self.paths}
        first = blocks[self.paths[0].id]
        for s in self.paths[1:]:
            other = blocks[s.id]
            for base, alt in ((first[1], other[1]), (first[2], other[2])):
                for site, items in base.items():
                    for sku, series in items.items():
                        for t in range(self.reveal):
                            m.add(alt[site][sku][t] == series[t])
        if self.criterion == "expected":
            objective = sum(s.weight * blocks[s.id][0] for s in self.paths)
        else:
            objective = m.new_int_var(0, self.maximum(), "maximum_cost")
            m.add_max_equality(objective, [b[0] for b in blocks.values()])

        def decode(solver):
            return StockPolicy(
                paths={k: b[3](solver) for k, b in blocks.items()},
                costs={k: solver.value(b[0]) for k, b in blocks.items()},
            )

        result = minimize(m, objective, clock, decode)
        result.details.update(
            denominator=self.denominator(), committed_periods=self.reveal, criterion=self.criterion
        )
        if isinstance(result.plan, StockPolicy):
            result.details["highest_cost_path"] = max(
                result.plan.costs, key=result.plan.costs.__getitem__
            )
        return result

    def audit(self, plan: StockPolicy):
        require(
            set(plan.paths) == set(plan.costs) == {s.id for s in self.paths}, "Missing scenario"
        )
        fixed = None
        for s in self.paths:
            current = plan.paths[s.id]
            value = self.scenario(s).audit(current)
            require(plan.costs[s.id] == value, "Scenario cost mismatch")
            prefix = {
                (kind, node, item): series[: self.reveal]
                for kind, data in enumerate([current.orders, current.shipments])
                for node, row in data.items()
                for item, series in row.items()
            }
            require(fixed is None or prefix == fixed, "Decisions use future information")
            fixed = prefix
        return (
            max(plan.costs.values())
            if self.criterion == "worst_case"
            else sum(s.weight * plan.costs[s.id] for s in self.paths)
        )
