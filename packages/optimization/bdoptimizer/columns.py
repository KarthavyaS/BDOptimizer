"""Restricted set-partitioning master with elementary route columns."""

from itertools import pairwise
from math import gcd, isqrt
from typing import Annotated, Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import Contract
from .delivery import Delivery, Trips, guided, matrix, route_bound, sweep
from .industrial import Solution, require
from .run import Budget

SCALE = 10000
Reward = Annotated[int, Field(strict=True, ge=-(10**17), le=10**17)]


class RouteProof(Contract):
    rewards: tuple[Reward, ...] = Field(min_length=1, max_length=64)


def distances(p):
    points = [p.depot, *[(s.x, s.y) for s in p.stops]]
    return [
        [(isqrt(4 * ((x - a) ** 2 + (y - b) ** 2)) + 1) // 2 for x, y in points] for a, b in points
    ]


def elementary(dist, loads, capacity):
    """Cheapest closed order per feasible subset by last-customer dynamic programming."""
    states = {
        (1 << (i - 1), i): (dist[0][i], (i,)) for i in range(1, len(loads)) if loads[i] <= capacity
    }
    tours = {}
    while states:
        nxt = {}
        for (mask, i), (cost, order) in states.items():
            trip = (cost + dist[i][0], order)
            if mask not in tours or trip < tours[mask]:
                tours[mask] = trip
            free = capacity - sum(loads[j] for j in order)
            for j in range(1, len(loads)):
                bit = 1 << (j - 1)
                if mask & bit or loads[j] > free:
                    continue
                key = mask | bit, j
                item = cost + dist[i][j], (*order, j)
                if key not in nxt or item < nxt[key]:
                    nxt[key] = item
        states = nxt
    return list(tours.values())


def walk_minimum(p, dist, rewards, witnesses=None):
    # Relax elementarity. Every legal trip is a walk in this acyclic
    # load graph. Repeated visits can only decrease the minimum.
    loads = [s.demand for s in p.stops]
    g = gcd(*loads)
    cap = p.capacity // g
    units = [q // g for q in loads]
    if cap > 128:
        cap = min(len(loads), p.capacity // min(loads))
        units = [1] * len(loads)
    labels = [{} for _ in range(cap + 1)]
    labels[0][0] = (0, ())
    best = 0
    for used, front in enumerate(labels):
        for i, (value, seq) in front.items():
            if witnesses is not None and seq and value + SCALE * dist[i][0] < 0:
                witnesses.append((value + SCALE * dist[i][0], seq))
            best = min(best, value + SCALE * dist[i][0])
            for j, u in enumerate(units, 1):
                if i == j or used + u > cap:
                    continue
                v = value + SCALE * dist[i][j] - rewards[j - 1]
                target = labels[used + u]
                if j not in target or v < target[j][0]:
                    target[j] = (v, (*seq, j))
    return best


def replay_routes(p, proof, witnesses=None):
    """Any rewards work. Charge enough per vehicle to cover every negative route."""
    reward = proof.rewards
    require(len(reward) == len(p.stops), "Wrong reward dimensions")
    dist = distances(p)
    if len(reward) <= 11:
        tours = elementary(dist, [0, *[s.demand for s in p.stops]], p.capacity)
        minimum = min(
            (c * SCALE - sum(reward[j - 1] for j in path) for c, path in tours), default=0
        )
    else:
        minimum = walk_minimum(p, dist, reward, witnesses)
    value = sum(reward) + min(0, minimum) * min(p.vehicles, len(reward))
    return max(0, -(-value // SCALE))


def greedy_price(dist, loads, capacity, rewards):
    """Generate feasible elementary prefixes with low insertion reduced costs."""
    for start in range(1, len(loads)):
        seq = [0, start, 0]
        cost = dist[0][start] * 2
        left = capacity - loads[start]
        remaining = set(range(1, len(loads))) - {start}
        while remaining:
            options = (
                (dist[a][i] + dist[i][b] - dist[a][b] - rewards[i - 1], i, k)
                for k, (a, b) in enumerate(pairwise(seq), 1)
                for i in remaining
                if loads[i] <= left
            )
            step = min(options, default=None)
            if step is None:
                break
            _, i, k = step
            a, b = seq[k - 1], seq[k]
            cost += dist[a][i] + dist[i][b] - dist[a][b]
            seq.insert(k, i)
            remaining.remove(i)
            left -= loads[i]
            yield cost, tuple(seq[1:-1])


def restricted_integer(columns, n, fleet, clock):
    m = cp.CpModel()
    flags = [m.new_bool_var("") for _ in columns]
    for i in range(1, n + 1):
        m.add_exactly_one([x for x, (_, path) in zip(flags, columns, strict=True) if i in path])
    m.add(sum(flags) <= fleet)
    m.minimize(sum(c * x for (c, _), x in zip(columns, flags, strict=True)))
    solver = cp.CpSolver()
    solver.parameters.random_seed = clock.options.seed
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = clock.left() * 0.45
    if solver.solve(m) in (cp.FEASIBLE, cp.OPTIMAL):
        selected = [col for col, x in zip(columns, flags, strict=True) if solver.value(x)]
        return sum(c for c, _ in selected), [list(path) for _, path in selected]
    return None


class ColumnDelivery(Contract):
    schema_version: Literal["1.5"]
    task: Literal["column_delivery"]
    problem: Delivery
    rounds: int = Field(default=35, ge=1, le=100, strict=True)

    @model_validator(mode="after")
    def scope(self) -> Self:
        if len(self.problem.stops) > 64 or self.problem.method != "auto":
            raise ValueError("Column generation requires 1-64 stops and an automatic inner request")
        return self

    def audit(self, plan: Trips):
        return self.problem.audit(plan)

    def optimize(self, clock: Budget):
        import numpy as np
        from scipy.optimize import linprog

        p = self.problem
        loads = [0, *[s.demand for s in p.stops]]
        if max(loads) > p.capacity or sum(loads) > p.capacity * p.vehicles:
            return Solution("INFEASIBLE", reason="Insufficient capacity")
        mat = matrix(p)
        baseline = route_bound(mat, loads, p.capacity)
        dist = mat.tolist()
        n = len(p.stops)
        fleet = min(p.vehicles, n)
        best = sweep(p, mat, loads, clock)
        if n > 11 and clock.left() and (not best or best[0] > baseline):
            seed_clock = Budget(
                clock.options.model_copy(update={"time_limit_seconds": clock.left() * 0.30})
            )
            best = guided(p, mat, loads, seed_clock, best)
        columns = {frozenset([i]): (dist[0][i] * 2, (i,)) for i in range(1, n + 1)}
        if best:
            for path in best[1]:
                columns[frozenset(path)] = (
                    sum(dist[i][j] for i, j in pairwise([0, *path, 0])),
                    tuple(path),
                )
        catalog = elementary(dist, loads, p.capacity) if n <= 11 and clock.left() else None
        trace = []
        walks = {}
        bound = baseline
        details = {
            "algorithm": "column_generation",
            "pricing": "elementary" if n <= 11 else "greedy",
            "distance_bound": baseline,
            "seed_cost": best[0] if best else None,
            "trace": trace,
        }
        for _ in range(self.rounds):
            if clock.left() < 0.01 or (best and best[0] == bound):
                break
            # Expensive fleet slack keeps the LP feasible even if only
            # singleton columns exist. It is absent from the integer solve.
            a = np.zeros((n, len(columns) + len(walks) + 1))
            for k, path in enumerate(columns):
                for i in path:
                    a[i - 1, k] = 1
            for k, path in enumerate(walks, len(columns)):
                for i in path:
                    a[i - 1, k] += 1
            costs = [c for c, _ in columns.values()] + list(walks.values())
            lp = linprog(
                [*costs, 1 + 2 * n * max(map(max, dist))],
                A_eq=a,
                b_eq=np.ones(n),
                A_ub=[[1] * len(costs) + [-1]],
                b_ub=[fleet],
                method="highs",
                options={"time_limit": clock.left() * 0.4},
            )
            if not lp.success:
                break
            rewards = lp.eqlin.marginals.tolist()
            fee = -float(lp.ineqlin.marginals[0])
            proof = RouteProof(rewards=tuple(round(v * SCALE) for v in rewards))
            witnesses = []
            valid = replay_routes(p, proof, witnesses)
            if valid > bound:
                bound = valid
                details.update(route_proof=proof.model_dump(), route_bound=valid)
            candidates = (
                catalog if catalog is not None else greedy_price(dist, loads, p.capacity, rewards)
            )
            negative = []
            for c, order in candidates:
                reduced = c + fee - sum(rewards[i - 1] for i in order)
                if reduced < -1e-7 and c < columns.get(frozenset(order), (10**15, ()))[0]:
                    negative.append((reduced, c, order))
            added = 0
            for _, c, order in sorted(negative):
                key = frozenset(order)
                if key not in columns or c < columns[key][0]:
                    columns[key] = (c, order)
                    added += 1
                if added >= max(8, n * 2):
                    break
            # Repeated-customer walks belong only to the relaxed master.
            # Their multiplicities restrict over-optimistic customer rewards.
            walk_count = 0
            for reduced, seq in sorted(witnesses):
                if reduced + SCALE * fee >= -1:
                    break
                if seq in walks:
                    continue
                cost = sum(dist[i][j] for i, j in pairwise((0, *seq, 0)))
                if len(set(seq)) == len(seq) and sum(loads[i] for i in seq) <= p.capacity:
                    if cost < columns.get(frozenset(seq), (10**15, ()))[0]:
                        columns[frozenset(seq)] = (cost, seq)
                        added += 1
                else:
                    walks[seq] = cost
                    walk_count += 1
                if walk_count >= n:
                    break
            trace.append(
                {
                    "relaxation_walks": walk_count,
                    "restricted_lp": float(lp.fun),
                    "fleet_slack": float(lp.x[-1]),
                    "added": added,
                    "certified": valid,
                }
            )
            if not added and not walk_count:
                break
        details["columns"] = len(columns)
        if clock.left() and (not best or best[0] > bound):
            candidate = restricted_integer(list(columns.values()), n, fleet, clock)
            if candidate and (not best or candidate[0] < best[0]):
                best = candidate
        details["before_guided"] = best[0] if best else None
        if clock.left() and (not best or best[0] > bound):
            best = guided(p, mat, loads, clock, best)
        if not best:
            return Solution(
                "UNKNOWN", bound=bound, details=details, reason="No feasible route partition found"
            )
        cost, routes = best
        plan = Trips(routes=tuple(tuple(p.stops[i - 1].id for i in path) for path in routes))
        return Solution("OPTIMAL" if cost == bound else "FEASIBLE", plan, cost, bound, details)
