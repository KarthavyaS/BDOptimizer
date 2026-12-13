"""Learn a priority ordering from checked schedule costs on nearby workloads."""

from math import dist, log1p

from pydantic import Field

from .core import Contract
from .quality import place
from .scheduling import check_schedule

RULES = ((1, 0, 35, 40), (1, 0, 100, 40), (1, 0, 35, 15), (1, 0, 70, 100), (0, 1, 60, 6))


def features(p):
    jobs = p.jobs
    ops = [op for j in jobs for op in j.operations]
    work = sum(min(c.duration for c in op.choices) for op in ops)
    horizon = max(1, max(j.release for j in jobs) - min(j.release for j in jobs))
    return (
        log1p(len(ops)),
        sum(len(o.choices) for o in ops) / len(ops),
        log1p(work / len(p.machines) / horizon),
        sum(j.due - j.release for j in jobs) / work,
        float(p.objective == "makespan"),
    )


class Observation(Contract):
    features: tuple[float, float, float, float, float]
    losses: tuple[float, float, float, float, float]


class Selector(Contract):
    rows: tuple[Observation, ...] = Field(min_length=1, max_length=1024)

    def order(self, p):
        x = features(p)
        neighbors = sorted(self.rows, key=lambda r: dist(x, r.features))[:3]
        return sorted(range(len(RULES)), key=lambda i: sum(row.losses[i] for row in neighbors))


def train_selector(problems):
    rows = []
    for p in problems:
        lengths = [sum(min(c.duration for c in o.choices) for o in j.operations) for j in p.jobs]
        minimum = min(c.duration for j in p.jobs for op in j.operations for c in op.choices)
        costs = []
        for r, d, k, penalty in RULES:
            keys = [
                r * j.release
                + d * (j.deadline if j.deadline is not None else j.due)
                + k * lengths[i] / j.weight
                for i, j in enumerate(p.jobs)
            ]
            plan = place(p, sorted(range(len(keys)), key=keys.__getitem__), penalty, minimum)
            check = check_schedule(p, plan) if plan else None
            costs.append(check.objective if check and check.passed else None)
        valid = [c for c in costs if c is not None]
        if valid:
            best = min(valid)
            rows.append(
                Observation.model_validate(
                    {
                        "features": features(p),
                        "losses": [
                            (c - best) / max(1, best) if c is not None else 1 + max(valid)
                            for c in costs
                        ],
                    }
                )
            )
    return Selector(rows=tuple(rows))
