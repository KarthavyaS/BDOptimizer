"""Collect routes from guided search and reoptimize compatible route sets."""

from itertools import pairwise
from random import Random
from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import model_validator

from .core import Contract
from .delivery import Delivery, Trips, guided, matrix, route_bound, sweep
from .industrial import Solution
from .run import Budget


def partition(pool, n, limit, best, seconds, seed):
    model = cp.CpModel()
    rows = [[] for _ in range(n + 1)]
    columns = list(pool.values())
    flags = []
    hint = {frozenset(path) for path in best[1]} if best else set()
    for _, path in columns:
        x = model.new_bool_var("")
        flags.append(x)
        if hint:
            model.add_hint(x, int(frozenset(path) in hint))
        for i in path:
            rows[i].append(x)
    for row in rows[1:]:
        model.add_exactly_one(row)
    model.add(sum(flags) <= limit)
    model.minimize(sum(x * c for x, (c, _) in zip(flags, columns, strict=True)))
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_time_in_seconds = seconds
    if solver.solve(model) in (cp.OPTIMAL, cp.FEASIBLE):
        chosen = [col for x, col in zip(flags, columns, strict=True) if solver.value(x)]
        return sum(c for c, _ in chosen), [list(path) for _, path in chosen]
    return None


class RouteSearch(Contract):
    schema_version: Literal["1.6"]
    task: Literal["route_search"]
    problem: Delivery

    @model_validator(mode="after")
    def scope(self) -> Self:
        if self.problem.method != "auto" or len(self.problem.stops) > 400:
            raise ValueError("Route search requires automatic delivery and 1–400 stops")
        return self

    def audit(self, plan):
        return self.problem.audit(plan)

    def optimize(self, clock):
        p = self.problem
        loads = [0, *[s.demand for s in p.stops]]
        if max(loads) > p.capacity or sum(loads) > p.capacity * p.vehicles:
            return Solution("INFEASIBLE", reason="Fleet capacity")
        if len(p.stops) <= 11:
            from .branch_price import branch_price

            return branch_price(p, clock)
        n = len(p.stops)
        d = matrix(p)
        dist = d.tolist()
        lower = route_bound(d, loads, p.capacity)
        best = sweep(p, d, loads, clock)
        rng = Random(clock.options.seed)
        trace = []
        pool = {}

        def keep(route):
            key = frozenset(route)
            cost = sum(dist[i][j] for i, j in pairwise([0, *route, 0]))
            if key not in pool or cost < pool[key][0]:
                pool[key] = (cost, tuple(route))

        for i in range(1, n + 1):
            keep([i])
        if best:
            for path in best[1]:
                keep(path)
        # Keep a spare vehicle for exchange moves while limiting empty-route scans.
        fleet = min(p.vehicles, len(best[1]) + 1 if best else n)
        limited = p.model_copy(update={"vehicles": fleet})
        while clock.left() > 0.06 and (best is None or best[0] > lower):
            seconds = min(12.0, clock.left() * 0.8)
            sub = Budget(clock.options.model_copy(update={"time_limit_seconds": seconds}))
            weight = rng.choice((0.06, 0.1, 0.15, 0.22, 0.32))
            start = best
            if best and trace:
                paths = [list(reversed(r)) if rng.random() < 0.5 else list(r) for r in best[1]]
                rng.shuffle(paths)
                start = (best[0], paths)
            trial = guided(limited, d, loads, sub, start, collect=keep, penalty=weight)
            if trial and (best is None or trial[0] < best[0]):
                best = trial
            guided_cost = best[0] if best else None
            if clock.left() > 0.2:
                candidate = partition(
                    pool, n, fleet, best, min(clock.left() * 0.85, 3.0), clock.options.seed
                )
                if candidate and (not best or candidate[0] < best[0]):
                    best = candidate
            trace.append(
                {"columns": len(pool), "guided": guided_cost, "cost": best[0] if best else None}
            )
            if best is None or seconds < 1:
                break
            if len(pool) > 14000:
                pool.clear()
                for path in best[1]:
                    keep(path)
        details = {"algorithm": "route_recombination", "trace": trace, "search_fleet": fleet}
        if not best:
            return Solution("UNKNOWN", bound=lower, details=details)
        cost, routes = best
        plan = Trips(routes=tuple(tuple(p.stops[i - 1].id for i in r) for r in routes))
        return Solution("OPTIMAL" if cost == lower else "FEASIBLE", plan, cost, lower, details)
