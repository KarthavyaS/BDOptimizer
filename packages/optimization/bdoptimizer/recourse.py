"""Scenario procurement via an extensive formulation or exact supporting cuts."""

from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .advanced import _search
from .core import Contract, Id, Positive, Units, integral, unique
from .industrial import Case, Solution, require, safe
from .run import Budget


class Supply(Contract):
    id: Id
    limit: Positive
    price: Units
    rush: Units
    excess: Units = 0


class Scenario(Contract):
    id: Id
    weight: Positive = 1
    demand: dict[Id, Units]


class Purchase(Contract):
    orders: dict[Id, Units]
    costs: dict[Id, int]


class Recourse(Case):
    task: Literal["recourse"]
    criterion: Literal["expected", "worst_case"]
    method: Literal["direct", "benders"] = "direct"
    items: tuple[Supply, ...] = Field(min_length=1)
    scenarios: tuple[Scenario, ...] = Field(min_length=1)
    budget: Units

    @model_validator(mode="after")
    def validate_model(self) -> Self:
        ids = [i.id for i in self.items]
        unique(ids, "item")
        unique([s.id for s in self.scenarios], "scenario")
        if any(set(s.demand) != set(ids) for s in self.scenarios):
            raise ValueError("Scenario needs all and only known items")
        safe(
            sum(
                s.weight
                * sum(
                    (i.limit + s.demand[i.id]) * (i.price + i.rush + i.excess) for i in self.items
                )
                for s in self.scenarios
            )
        )
        return self

    def denominator(self):
        return sum(s.weight for s in self.scenarios) if self.criterion == "expected" else 1

    def audit(self, plan: Purchase):
        require(set(plan.orders) == {i.id for i in self.items}, "Item mismatch")
        spend = sum(i.price * plan.orders[i.id] for i in self.items)
        require(
            spend <= self.budget and all(plan.orders[i.id] <= i.limit for i in self.items),
            "Commitment exceeds limits",
        )
        costs = {}
        for s in self.scenarios:
            cost = spend
            for i in self.items:
                gap = s.demand[i.id] - plan.orders[i.id]
                cost += gap * i.rush if gap >= 0 else -gap * i.excess
            costs[s.id] = cost
        require(costs == plan.costs, "Scenario costs disagree")
        return (
            max(costs.values())
            if self.criterion == "worst_case"
            else sum(s.weight * costs[s.id] for s in self.scenarios)
        )

    def optimize(self, clock: Budget):
        m = cp.CpModel()
        x = {i.id: m.new_int_var(0, i.limit, "order") for i in self.items}
        spend = sum(i.price * x[i.id] for i in self.items)
        m.add(spend <= self.budget)
        theta = {}
        for s in self.scenarios:
            upper = sum(max(s.demand[i.id] * i.rush, i.limit * i.excess) for i in self.items)
            theta[s.id] = m.new_int_var(0, upper, "recourse")
            if self.method == "direct":
                parts = []
                for i in self.items:
                    diff = x[i.id] - s.demand[i.id]
                    val = m.new_int_var(
                        0, max(i.limit * i.excess, s.demand[i.id] * i.rush), "adjustment"
                    )
                    m.add_max_equality(val, [diff * i.excess, -diff * i.rush])
                    parts.append(val)
                m.add(theta[s.id] == sum(parts))
        if self.criterion == "expected":
            m.minimize(
                spend * self.denominator() + sum(s.weight * theta[s.id] for s in self.scenarios)
            )
        else:
            worst = m.new_int_var(
                0,
                max(
                    sum(max(s.demand[i.id] * i.rush, i.limit * i.excess) for i in self.items)
                    for s in self.scenarios
                ),
                "worst",
            )
            m.add_max_equality(worst, list(theta.values()))
            m.minimize(spend + worst)
        cuts = lower = iterations = 0
        best = cost = None
        while clock.left():
            solver, state = _search(m, clock.options, clock.deadline)
            if state == cp.UNKNOWN:
                break
            if state == cp.INFEASIBLE:
                raise ArithmeticError("Zero ordering must be feasible")
            iterations += 1
            lower = max(lower, integral(solver.best_objective_bound))
            orders = {k: solver.value(v) for k, v in x.items()}
            costs = {}
            for s in self.scenarios:
                slopes = {
                    i.id: i.excess if orders[i.id] >= s.demand[i.id] else -i.rush
                    for i in self.items
                }
                charge = sum(v * (orders[k] - s.demand[k]) for k, v in slopes.items())
                costs[s.id] = solver.value(spend) + charge
                if self.method == "benders" and solver.value(theta[s.id]) < charge:
                    # The selected affine piece is a lower bound everywhere.
                    m.add(theta[s.id] >= sum(v * (x[k] - s.demand[k]) for k, v in slopes.items()))
                    cuts += 1
            candidate = Purchase(orders=orders, costs=costs)
            actual = self.audit(candidate)
            if cost is None or actual < cost:
                cost, best = actual, candidate
            if lower == cost or state != cp.OPTIMAL or self.method == "direct":
                break
        return Solution(
            "OPTIMAL" if cost == lower else "FEASIBLE" if best else "UNKNOWN",
            best,
            cost,
            lower,
            {
                "denominator": self.denominator(),
                "method": self.method,
                "cuts": cuts,
                "iterations": iterations,
            },
        )
