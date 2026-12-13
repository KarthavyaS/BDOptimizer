"""Capacitated static delivery. Rounded Cartesian distances, depot at position zero."""

from functools import lru_cache
from itertools import pairwise
from math import atan2, isqrt
from typing import Annotated, Literal, Self

import numpy as np
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from pydantic import Field, model_validator

from .core import Contract, Id, Positive, unique
from .industrial import Solution, require
from .run import Budget

Axis = Annotated[int, Field(strict=True, ge=-1000000, le=1000000)]


class Drop(Contract):
    id: Id
    x: Axis
    y: Axis
    demand: Positive


class Trips(Contract):
    routes: tuple[tuple[Id, ...], ...]


def matrix(p):
    xy = np.array([p.depot, *[(d.x, d.y) for d in p.stops]], dtype=np.int64)
    x, y = xy.T
    return np.floor(np.sqrt((x[:, None] - x) ** 2 + (y[:, None] - y) ** 2) + 0.5).astype(np.int32)


def route_bound(dist, load, capacity):
    # Any feasible collection of closed trips is connected and costs at least
    # its spanning tree. Singleton trips may reuse the depot edge twice.
    nearest = dist[0].copy()
    tree = 0
    inf = 10**8
    for _ in range(len(dist)):
        i = int(np.argmin(nearest))
        tree += int(nearest[i])
        nearest[i] = inf
        np.minimum(nearest, dist[i], out=nearest, where=nearest != inf)
    count = (sum(load) + capacity - 1) // capacity
    degree = 2 * count * int(dist[0, 1:].min())
    for i in range(1, len(dist)):
        row = dist[i].copy()
        row[i] = inf
        a, b = np.partition(row, 1)[:2]
        degree += min(int(a) + int(b), 2 * int(dist[0, i]))
    return max(tree, (degree + 1) // 2)


def exact_routes(dist, loads, vehicles, capacity, clock):
    """Held-Karp tours followed by a capacity constrained set partition."""
    n = len(loads) - 1
    full = (1 << n) - 1

    @lru_cache(None)
    def path(mask, last):
        prev = mask ^ (1 << (last - 1))
        if not prev:
            return int(dist[0, last]), (last,)
        choices = []
        for k in range(1, n + 1):
            if prev & (1 << (k - 1)):
                cost, seq = path(prev, k)
                choices.append((cost + int(dist[k, last]), (*seq, last)))
        return min(choices)

    tours = {}
    for mask in range(1, full + 1):
        if not clock.left():
            raise TimeoutError
        nodes = [i for i in range(1, n + 1) if mask & (1 << (i - 1))]
        if sum(loads[i] for i in nodes) > capacity:
            continue
        tours[mask] = min(
            (cost + int(dist[i, 0]), seq) for i in nodes for cost, seq in [path(mask, i)]
        )

    @lru_cache(None)
    def split(mask, v):
        if not mask:
            return 0, ()
        if not v:
            return None
        if not clock.left():
            raise TimeoutError
        best = None
        part = mask
        while part:
            if part & (mask & -mask) and part in tours:
                tail = split(mask ^ part, v - 1)
                if tail is not None:
                    cost, seq = tours[part]
                    candidate = cost + tail[0], (seq, *tail[1])
                    if best is None or candidate[0] < best[0]:
                        best = candidate
            part = (part - 1) & mask
        return best

    return split(full, vehicles)


def sweep(p, dist, loads, clock):
    x, y = p.depot
    order = sorted(
        range(1, len(loads)), key=lambda i: atan2(p.stops[i - 1].y - y, p.stops[i - 1].x - x)
    )
    best = None
    for step in range(min(8, len(order))):
        if not clock.left():
            break
        first = step * len(order) // min(8, len(order))
        trips = [[]]
        free = p.capacity
        for node in order[first:] + order[:first]:
            if loads[node] > free:
                trips.append([])
                free = p.capacity
            trips[-1].append(node)
            free -= loads[node]
        if len(trips) > p.vehicles:
            continue
        total = 0
        for route in trips:
            # Best insertion then 2-opt. The straight-line matrix is symmetric.
            improved = [0, 0]
            for i in route:
                pos = min(
                    range(1, len(improved)),
                    key=lambda k: (
                        int(dist[improved[k - 1], i])
                        + int(dist[i, improved[k]])
                        - int(dist[improved[k - 1], improved[k]])
                    ),
                )
                improved.insert(pos, i)
            for _ in range(3):
                changed = False
                for i in range(1, len(improved) - 2):
                    if not clock.left():
                        return best
                    for j in range(i + 1, len(improved) - 1):
                        a, b, c, d = improved[i - 1], improved[i], improved[j], improved[j + 1]
                        if dist[a, c] + dist[b, d] < dist[a, b] + dist[c, d]:
                            improved[i : j + 1] = reversed(improved[i : j + 1])
                            changed = True
                if not changed:
                    break
            route[:] = improved[1:-1]
            total += sum(int(dist[a, b]) for a, b in pairwise(improved))
        if best is None or total < best[0]:
            best = total, trips
    return best


def guided(p, dist, loads, clock, incumbent, *, collect=None, penalty=None):
    manager = pywrapcp.RoutingIndexManager(len(loads), min(p.vehicles, len(loads) - 1), 0)
    model = pywrapcp.RoutingModel(manager)
    model.SetArcCostEvaluatorOfAllVehicles(model.RegisterTransitMatrix(dist.tolist()))
    model.AddDimensionWithVehicleCapacity(
        model.RegisterUnaryTransitVector(loads), 0, [p.capacity] * model.vehicles(), True, "Load"
    )
    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    )
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    if penalty is not None:
        params.guided_local_search_lambda_coefficient = penalty
    if collect is not None:

        def sample_routes():
            for v in range(model.vehicles()):
                idx = model.Start(v)
                route = []
                while not model.IsEnd(idx):
                    idx = model.NextVar(idx).Value()
                    if not model.IsEnd(idx):
                        route.append(manager.IndexToNode(idx))
                if route:
                    collect(route)

        model.AddAtSolutionCallback(sample_routes)
    ms = int(clock.left() * 1000)
    if ms < 1:
        return incumbent
    params.time_limit.FromMilliseconds(ms)
    # Set search parameters before constructing a warm assignment.
    model.CloseModelWithParameters(params)
    seed = model.ReadAssignmentFromRoutes(incumbent[1], True) if incumbent else None
    assignment = (
        model.SolveFromAssignmentWithParameters(seed, params)
        if seed
        else model.SolveWithParameters(params)
    )
    if assignment is None or incumbent and assignment.ObjectiveValue() >= incumbent[0]:
        return incumbent
    routes = []
    for v in range(model.vehicles()):
        idx = model.Start(v)
        route = []
        while not model.IsEnd(idx):
            idx = assignment.Value(model.NextVar(idx))
            if not model.IsEnd(idx):
                route.append(manager.IndexToNode(idx))
        if route:
            routes.append(route)
    return assignment.ObjectiveValue(), routes


class Delivery(Contract):
    schema_version: Literal["1.4"]
    task: Literal["delivery"]
    depot: tuple[Axis, Axis]
    stops: tuple[Drop, ...] = Field(min_length=1, max_length=3000)
    capacity: Positive
    vehicles: Positive
    method: Literal["auto", "exact", "guided", "sweep"] = "auto"

    @model_validator(mode="after")
    def validate_data(self) -> Self:
        unique([d.id for d in self.stops], "stop")
        if self.method == "exact" and len(self.stops) > 11:
            raise ValueError("Exact subset enumeration supports up to 11 stops")
        return self

    def audit(self, plan: Trips):
        require(len(plan.routes) <= self.vehicles, "Fleet size exceeded")
        remaining = {s.id: s for s in self.stops}
        cost = 0
        for route in plan.routes:
            require(bool(route), "Empty route")
            used = 0
            points = [self.depot]
            for k in route:
                require(k in remaining, "Unknown or duplicate stop")
                stop = remaining.pop(k)
                used += stop.demand
                points.append((stop.x, stop.y))
            require(used <= self.capacity, "Overloaded trip")
            points.append(self.depot)
            for (a, b), (x, y) in pairwise(points):
                cost += (isqrt(4 * ((a - x) ** 2 + (b - y) ** 2)) + 1) // 2
        require(not remaining, "Missing stop")
        return cost

    def optimize(self, clock: Budget):
        loads = [0, *[s.demand for s in self.stops]]
        if max(loads) > self.capacity or sum(loads) > self.capacity * self.vehicles:
            return Solution("INFEASIBLE", reason="Insufficient capacity")
        dist = matrix(self)
        lower = route_bound(dist, loads, self.capacity)
        n = len(self.stops)
        method = self.method
        if method == "auto":
            method = "exact" if n <= 11 else "guided" if n <= 400 else "sweep"
        details = {"algorithm": method, "distance_bound": lower}
        best = sweep(self, dist, loads, clock)
        details["sweep_cost"] = best[0] if best else None
        if method == "exact":
            try:
                exact = exact_routes(dist, loads, self.vehicles, self.capacity, clock)
                if exact is None:
                    require(best is None, "Exact search contradicts a feasible trip")
                    return Solution("INFEASIBLE", reason="Exhausted feasible partitions")
                require(
                    lower <= exact[0] and (best is None or best[0] >= exact[0]),
                    "Invalid route bound or exact search",
                )
                best = exact
                lower = exact[0]
            except TimeoutError:
                details["interrupted"] = True
        elif (
            (method == "guided" or (self.method == "auto" and not best and n <= 1000))
            and clock.left()
            and (not best or best[0] > lower)
        ):
            details["algorithm"] = "guided"
            best = guided(self, dist, loads, clock, best)
        if best is None:
            return Solution(
                "UNKNOWN", bound=lower, details=details, reason="No checked partition found"
            )
        cost, routes = best
        plan = Trips(routes=tuple(tuple(self.stops[k - 1].id for k in route) for route in routes))
        details["loads"] = [sum(loads[k] for k in route) for route in routes]
        details["selection"] = (
            "explicit"
            if self.method != "auto"
            else (
                "small exact partition"
                if n <= 11
                else "guided search"
                if details["algorithm"] == "guided"
                else "large fleet sweep"
            )
        )
        details["route_costs"] = [
            sum(int(dist[i, j]) for i, j in pairwise([0, *route, 0])) for route in routes
        ]
        return Solution("OPTIMAL" if cost == lower else "FEASIBLE", plan, cost, lower, details)
