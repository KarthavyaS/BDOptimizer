"""Time-indexed start relaxation with exact replay of inequality multipliers."""

from .industrial import require

SCALE = 100000


def domains(p):
    # Columns are (objective, sparse inequality coefficients). Exactly one
    # column per operation, relaxed to a convex combination of legal starts.
    locks = {a.operation: a for a in p.frozen}
    rows = {}
    rhs = []

    def index(key, b):
        if key not in rows:
            rows[key] = len(rows)
            rhs.append(b)
        return rows[key]

    down = {m.id: m.outages for m in p.machines}
    groups = []
    ends = []
    for j in p.jobs:
        latest = min(
            p.horizon, j.deadline + j.return_minutes if j.deadline is not None else p.horizon
        )
        for k, op in enumerate(j.operations):
            choices = []
            last = k == len(j.operations) - 1
            lock = locks.get(op.id)
            for c in op.choices:
                if lock and lock.machine != c.machine:
                    continue
                for t in range(j.release, latest - c.duration + 1):
                    end = t + c.duration
                    if lock and lock.start != t:
                        continue
                    if any(w.start < end and w.end > t for w in down[c.machine]):
                        continue
                    entries = [(index(("m", c.machine, x), 1), 1) for x in range(t, end)]
                    if k:
                        entries.append((index(("p", j.id, k), 0), -t))
                    if not last:
                        entries.append((index(("p", j.id, k + 1), 0), end))
                    elif p.objective == "makespan":
                        entries.append((index(("e", j.id), 0), end))
                    cost = (
                        j.weight * max(0, end - j.return_minutes - j.due)
                        if last and p.objective == "weighted_tardiness"
                        else 0
                    )
                    choices.append((cost, entries))
            if not choices:
                return None
            groups.append(choices)
        if p.objective == "makespan":
            ends.append((index(("e", j.id), 0), -p.horizon))
    if ends:
        groups.append([(0, []), (p.horizon, ends)])
    return groups, rhs


def eligible(p):
    return (
        p.horizon <= 256
        and p.horizon * sum(len(o.choices) for j in p.jobs for o in j.operations) <= 16000
    )


def evaluate(data, prices):
    groups, rhs = data
    require(
        len(rhs) == len(prices) and all(type(x) is int and x >= 0 for x in prices),
        "Invalid LP prices",
    )
    total = -sum(x * b for x, b in zip(prices, rhs, strict=True))
    for group in groups:
        total += min(c * SCALE + sum(prices[i] * a for i, a in rows) for c, rows in group)
    return max(0, -(-total // SCALE))


def time_lp(p, clock):
    if not eligible(p):
        return None
    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix

    data = domains(p)
    if not data or not clock.left():
        return None
    groups, rhs = data
    cost = []
    eq = []
    ii, jj, vv = [], [], []
    for g, group in enumerate(groups):
        for c, rows in group:
            for i, a in rows:
                ii.append(i)
                jj.append(len(cost))
                vv.append(a)
            eq.append(g)
            cost.append(c)
    a = coo_matrix((vv, (ii, jj)), shape=(len(rhs), len(cost)))
    e = coo_matrix(([1] * len(cost), (eq, range(len(cost)))), shape=(len(groups), len(cost)))
    if not clock.left():
        return None
    lp = linprog(
        cost,
        A_ub=a,
        b_ub=rhs,
        A_eq=e,
        b_eq=[1] * len(groups),
        method="highs",
        options={"time_limit": clock.left() * 0.25},
    )
    if not lp.success:
        return None
    prices = [max(0, round(-y * SCALE)) for y in lp.ineqlin.marginals.tolist()]
    return {
        "bound": evaluate(data, prices),
        "prices": prices,
        "columns": len(cost),
        "lp_value": float(lp.fun),
    }
