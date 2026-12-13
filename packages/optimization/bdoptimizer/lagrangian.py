"""Capacity decomposition for chains. Floating point picks prices only."""

from math import ceil

import numpy as np
from pydantic import Field

from .core import Contract, Positive, Units
from .dual import SCALE, capacities, work
from .industrial import require


class ChainProof(Contract):
    width: Positive
    prices: tuple[Units, ...] = Field(min_length=1, max_length=128)


def replay_chains(p, proof: ChainProof) -> int:
    """Integer lower bound. Split each job's minimum work into up to four groups.

    Minute i (one-based) ends at or after release+i. Completion is at least
    its end plus duration-i. For the whole group use the weakest two offsets.
    Each minute pays 1/duration of the tardiness cost and one capacity price.
    """
    require(p.objective == "weighted_tardiness", "Wrong objective")
    h = proof.width
    q = (*proof.prices, 0)
    cap = capacities(p, h, len(q) - 1)
    score = -sum(a * b for a, b in zip(q[:-1], cap, strict=True))
    for job in p.jobs:
        d = sum(min(c.duration for c in op.choices) for op in job.operations)
        r, due = job.release, job.due + job.return_minutes
        charge = 0
        for group in range(4):
            a, b = d * group // 4, d * (group + 1) // 4
            if a == b:
                continue
            first = min((r + a) // h, len(q) - 1)
            charge += (b - a) * min(
                d * q[i] + SCALE * job.weight * max(0, max(r + d, i * h + 1 + d - b) - due)
                for i in range(first, len(q))
            )
        score += charge // d
    return max(0, -(-score // SCALE))


def decompose(p, clock, bins=64, steps=65):
    """Maximize a concave price dual by projected limited-memory updates."""
    from scipy.optimize import minimize

    jobs = work(p)
    end = min(
        p.horizon,
        max(j.release for j in jobs) + ceil(sum(j.duration for j in jobs) / len(p.machines)),
    )
    width = max(1, ceil(end / bins))
    count = ceil(end / width)
    capacity = np.array(capacities(p, width, count), dtype=float)
    duration, release, due, weight = np.asarray(jobs, dtype=float).T
    # Relax all minimum-work minutes together for fast price discovery.
    # Integer replay subsequently separates them into four groups.
    knots = width * np.arange(count + 1)
    earliest = np.maximum((release + duration)[:, None], knots + 1)
    penalty = weight[:, None] * np.maximum(0, earliest - due[:, None])
    penalty[:, :count][release[:, None] >= knots[1:]] = np.inf
    idx = np.arange(len(jobs))
    best = 0.0
    selected = np.zeros(count)
    calls = 0

    def objective(q):
        nonlocal best, selected, calls
        if not clock.left():
            raise TimeoutError
        calls += 1
        cost = penalty + duration[:, None] * np.append(q, 0)
        chosen = cost.argmin(axis=1)
        value = float(cost[idx, chosen].sum() - capacity @ q)
        if value > best:
            best, selected = value, q.copy()
        gradient = capacity - np.bincount(chosen, weights=duration, minlength=count + 1)[:-1]
        return -value, gradient

    initial = np.median(weight / duration) * end * 0.5 * (1 - knots[:-1] / end) ** 2
    try:
        minimize(
            objective,
            initial,
            jac=True,
            method="L-BFGS-B",
            bounds=[(0, 10**6)] * count,
            options={"maxiter": steps, "maxcor": 6, "ftol": 1e-10},
        )
    except TimeoutError:
        pass
    proof = ChainProof(
        width=width, prices=tuple(max(0, min(10**9, round(float(v) * SCALE))) for v in selected)
    )
    return replay_chains(p, proof), proof, calls
