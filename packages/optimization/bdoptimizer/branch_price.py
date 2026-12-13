"""Small CVRP branch-and-price with complete subset pricing at each node."""

import numpy as np
from scipy.optimize import linprog

from .columns import SCALE, distances, elementary
from .delivery import Trips, matrix, route_bound, sweep
from .industrial import Solution


def branch_price(p, clock):
    n = len(p.stops)
    loads = [0, *[s.demand for s in p.stops]]
    d = matrix(p)
    baseline = route_bound(d, loads, p.capacity)
    best = sweep(p, d, loads, clock)
    catalog = {
        frozenset(path): (cost, path) for cost, path in elementary(distances(p), loads, p.capacity)
    }
    # The cheapest order dominates all other routes with the same customers.
    pending: list[
        tuple[frozenset[int], frozenset[frozenset[int]], tuple[frozenset[int], ...], int]
    ] = [(frozenset(range(1, n + 1)), frozenset(), (), 0)]
    stats = {
        "algorithm": "branch_price",
        "nodes": 0,
        "branches": 0,
        "priced": 0,
        "root_bound": baseline,
    }
    fleet = min(n, p.vehicles)
    while pending and clock.left() > 0.005:
        left, banned, chosen, paid = pending.pop()
        stats["nodes"] += 1
        slots = fleet - len(chosen)
        if not left:
            if best is None or paid < best[0]:
                best = paid, [catalog[k][1] for k in chosen]
            continue
        if (
            slots <= 0
            or sum(loads[i] for i in left) > p.capacity * slots
            or (best and paid >= best[0])
        ):
            continue
        allowed = [k for k in catalog if k <= left and k not in banned]
        if not allowed:
            continue
        active = [k for k in allowed if len(k) == 1]
        ids = sorted(left)
        penalty = 1 + int(d.max()) * 2 * n
        # Artificial customer columns make every restricted LP feasible.
        lp = None
        while True:
            if clock.left() <= 0.005:
                pending.append((left, banned, chosen, paid))
                break
            eq = np.array([[int(i in k) for k in active] for i in ids], dtype=float)
            lp = linprog(
                [catalog[k][0] for k in active] + [penalty] * len(ids),
                A_eq=np.hstack((eq, np.eye(len(ids)))),
                b_eq=np.ones(len(ids)),
                A_ub=[[1] * len(active) + [0] * len(ids)],
                b_ub=[slots],
                method="highs",
                options={"time_limit": clock.left()},
            )
            if not lp.success:
                pending.append((left, banned, chosen, paid))
                break
            dual = dict(zip(ids, lp.eqlin.marginals.tolist(), strict=True))
            reduced = []
            present = set(active)
            for k in allowed:
                if k not in present:
                    reduced_cost = catalog[k][0] - sum(dual[i] for i in k) - lp.ineqlin.marginals[0]
                    if reduced_cost < -1e-7:
                        reduced.append((reduced_cost, catalog[k][1]))
            if reduced:
                new = sorted(reduced)[: max(8, len(ids))]
                active.extend(frozenset(route) for _, route in new)
                stats["priced"] += len(new)
                continue
            # Prune only using integer dual repair over ALL legal columns.
            rewards = {i: round(value * SCALE) for i, value in dual.items()}
            least = min(catalog[k][0] * SCALE - sum(rewards[i] for i in k) for k in allowed)
            certified = paid - (-(sum(rewards.values()) + slots * min(0, least)) // SCALE)
            if not chosen and not banned:
                stats["root_bound"] = max(baseline, certified)
            if best and certified >= best[0]:
                break
            fractional = [
                (abs(x - 0.5), i) for i, x in enumerate(lp.x[: len(active)]) if 1e-7 < x < 1 - 1e-7
            ]
            picked = [k for k, x in zip(active, lp.x[: len(active)], strict=True) if x > 0.5]
            if len(picked) <= slots and sorted(i for k in picked for i in k) == ids:
                val = paid + sum(catalog[k][0] for k in picked)
                if not best or val < best[0]:
                    best = val, [catalog[k][1] for k in (*chosen, *picked)]
                if certified >= best[0]:
                    break
            # Even a positive artificial LP solution is not an infeasibility
            # proof. Branch deterministically when floating-point pricing stalls.
            branch = active[min(fractional)[1]] if fractional else max(allowed, key=len)
            stats["branches"] += 1
            pending.append((left, banned | {branch}, chosen, paid))
            pending.append((left - branch, banned, (*chosen, branch), paid + catalog[branch][0]))
            break
        if not clock.left() or (lp is not None and not lp.success):
            break
    stats["complete"] = not pending
    if best is None:
        return Solution("UNKNOWN" if pending else "INFEASIBLE", details=stats)
    cost, routes = best
    plan = Trips(routes=tuple(tuple(p.stops[i - 1].id for i in path) for path in routes))
    lower = stats["root_bound"] if pending else cost
    return Solution("OPTIMAL" if lower == cost else "FEASIBLE", plan, cost, lower, stats)
