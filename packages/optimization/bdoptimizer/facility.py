"""Capacitated warehouse location with splittable integral deliveries."""

from typing import Literal, Self

import highspy as hs
from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .advanced import _search
from .compiler import Column, Model, Row
from .core import MAX_TOTAL, Positive, Units, integral
from .run import Budget, Request
from .solvers import solve_model


class Facility(Request):
    task: Literal["facility"]
    method: Literal["milp", "benders"] = "benders"
    supplies: tuple[tuple[Positive, Units], ...] = Field(min_length=1)
    clients: tuple[tuple[Units, ...], ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_data(self) -> Self:
        if any(len(d) != len(self.supplies) + 1 or not d[0] for d in self.clients):
            raise ValueError("Expected positive demand and one unit cost per site")
        if (
            sum(f for _, f in self.supplies)
            + 2 * sum(k for k, _ in self.supplies) * max(max(d[1:]) for d in self.clients)
            > MAX_TOTAL
        ):
            raise ValueError("Unsafe facility costs")
        return self


def audit(p: Facility, opened, flows):
    if any(
        y not in (0, 1) or min(row) < 0 or sum(row) > k * y
        for y, row, (k, _) in zip(opened, flows, p.supplies, strict=True)
    ):
        raise ArithmeticError("Warehouse capacity violation")
    cost = sum(y * f for y, (_, f) in zip(opened, p.supplies, strict=True))
    for d, amounts in zip(p.clients, zip(*flows, strict=True), strict=True):
        if sum(amounts) != d[0]:
            raise ArithmeticError("Unserved customer demand")
        cost += sum(c * q for c, q in zip(d[1:], amounts, strict=True))
    return cost


def direct(p: Facility, clock: Budget):
    n, m = len(p.supplies), len(p.clients)
    columns = [Column("open", 1, f) for _, f in p.supplies]
    rows = []
    for i, (k, _) in enumerate(p.supplies):
        terms = [(i, -k)]
        for d in p.clients:
            terms.append((len(columns), 1))
            columns.append(Column("flow", min(d[0], k), d[i + 1]))
        rows.append(Row("capacity", tuple(terms), 0))
    for j, d in enumerate(p.clients):
        rows.append(Row("demand", tuple((n + i * m + j, 1) for i in range(n)), d[0], True))
    if not clock.left():
        return clock.finish(p, "UNKNOWN", "Budget exhausted")
    r = solve_model(
        Model(tuple(columns), tuple(rows)),
        clock.options.model_copy(update={"time_limit_seconds": clock.left(), "solver": "highs"}),
    )
    if not r.values:
        return clock.finish(p, r.status, r.reason)
    opened = r.values[:n]
    flows = [r.values[i : i + m] for i in range(n, len(columns), m)]
    cost = audit(p, opened, flows)
    if cost != r.objective:
        raise ArithmeticError("Facility cost mismatch")
    return clock.finish(
        p,
        r.status,
        r.reason,
        cost=cost,
        bound=r.bound,
        plan={"opened": opened, "flows": flows},
        method=p.method,
    )


def solve_facility(p: Facility, clock: Budget):
    demand = sum(d[0] for d in p.clients)
    if sum(k for k, _ in p.supplies) < demand:
        return clock.finish(p, "INFEASIBLE", "Total warehouse capacity below demand")
    if p.method == "milp":
        return direct(p, clock)

    # A complete network guarantees feasible recourse whenever total capacity suffices.
    master = cp.CpModel()
    ys = [master.new_bool_var("open") for _ in p.supplies]
    capacity = [k * y for y, (k, _) in zip(ys, p.supplies, strict=True)]
    master.add(sum(capacity) >= demand)
    theta = master.new_int_var(
        sum(d[0] * min(d[1:]) for d in p.clients),
        sum(d[0] * max(d[1:]) for d in p.clients),
        "shipping",
    )
    # Tighten the master with a separable nearest-open-site bound. For any
    # price t the cheapest open lane costs at least t minus all open discounts.
    # This ignores shared capacity and is therefore valid for every split.
    if len(ys) <= 40:
        nearest = []
        for d in p.clients:
            prices = d[1:]
            price = master.new_int_var(min(prices), max(prices), "nearest")
            for t in sorted(set(prices))[1:]:
                master.add(
                    price >= t - sum((t - c) * y for c, y in zip(prices, ys, strict=True) if c < t)
                )
            nearest.append(price * d[0])
        master.add(theta >= sum(nearest))
    master.minimize(theta + sum(y * f for y, (_, f) in zip(ys, p.supplies, strict=True)))

    lp = hs.Highs()
    lp.silent()
    lp.setOptionValue("threads", 1)
    x = [[lp.addVariable(obj=d[i + 1]) for d in p.clients] for i in range(len(ys))]
    limits = [lp.addConstr(lp.qsum(row) <= 0) for row in x]
    for j, d in enumerate(p.clients):
        lp.addConstr(lp.qsum(row[j] for row in x) == d[0])
    best = None
    plan = None
    lower = 0
    cuts = 0
    while clock.left() > 0:
        s, status = _search(master, clock.options, clock.deadline)
        if status == cp.UNKNOWN:
            break
        if status == cp.INFEASIBLE:
            raise ArithmeticError("Unexpected infeasible location master")
        lower = max(lower, integral(s.best_objective_bound))
        if best is not None and lower >= best:
            break
        opened = [s.value(y) for y in ys]
        for i, (k, _) in enumerate(p.supplies):
            lp.changeRowBounds(limits[i].index, -hs.kHighsInf, k * opened[i])
        if not clock.left():
            break
        lp.setOptionValue("time_limit", clock.left())
        lp.run()
        if lp.getModelStatus() == hs.HighsModelStatus.kTimeLimit:
            break
        if lp.getModelStatus() != hs.HighsModelStatus.kOptimal:
            raise RuntimeError("Transportation LP failed")
        flows = [[integral(lp.val(v)) for v in row] for row in x]
        cost = audit(p, opened, flows)
        # Reconstruct a dual-feasible integral cut. Reject any primal/dual discrepancy.
        gamma = [max(0, round(-lp.constrDual(c))) for c in limits]
        intercept = sum(
            d[0] * min(c + g for c, g in zip(d[1:], gamma, strict=True)) for d in p.clients
        )
        fixed = sum(f * opened[i] for i, (_, f) in enumerate(p.supplies))
        dual = intercept - sum(gamma[i] * k * opened[i] for i, (k, _) in enumerate(p.supplies))
        if dual != cost - fixed:
            raise ArithmeticError("Shipping dual failed exact verification")
        if best is None or cost < best:
            plan = {"opened": opened, "flows": flows}
            best = cost
        if best <= lower:
            break
        if status != cp.OPTIMAL:
            break
        master.add(theta >= intercept - sum(g * v for g, v in zip(gamma, capacity, strict=True)))
        cuts += 1
    proven = best == lower
    return clock.finish(
        p,
        "OPTIMAL" if proven else "FEASIBLE" if plan else "UNKNOWN",
        "Bounds met" if proven else "Search incomplete",
        plan=plan,
        cost=best,
        bound=lower,
        cuts=cuts,
        method=p.method,
    )
