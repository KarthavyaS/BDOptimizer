"""Checkable capacity-price bounds for the weighted tardiness objective."""

from math import ceil
from typing import NamedTuple

import numpy as np

from .core import Contract, Positive, Units
from .industrial import require
from .scheduling import Scheduling

SCALE = 1000


class PriceProof(Contract):
    width: Positive
    prices: tuple[Units, ...]


class Work(NamedTuple):
    duration: int
    release: int
    due: int
    weight: int


def work(p: Scheduling):
    return [
        Work(
            sum(min(c.duration for c in op.choices) for op in j.operations),
            j.release,
            j.due + j.return_minutes,
            j.weight,
        )
        for j in p.jobs
    ]


def capacities(p, width, count):
    """Machine minutes net of outages, with a free unbounded tail."""
    result = []
    for k in range(count):
        a, b = k * width, (k + 1) * width
        result.append(
            len(p.machines) * width
            - sum(max(0, min(b, w.end) - max(a, w.start)) for m in p.machines for w in m.outages)
        )
    return result


def verify_prices(p: Scheduling, proof: PriceProof):
    # For every job, distribute its lateness charge equally across the first
    # duration executed minutes. Each minute ends no later than completion.
    require(p.objective == "weighted_tardiness", "Wrong bound units")
    width = proof.width
    prices = (*proof.prices, 0)
    capacity = capacities(p, width, len(proof.prices))
    score = -sum(q * v for q, v in zip(proof.prices, capacity, strict=True))
    for duration, r, d, w in work(p):
        # The tail includes jobs released after the last priced bucket.
        first = min(r // width, len(prices) - 1)
        score += min(
            duration * prices[i] + SCALE * w * max(0, max(r + duration, i * width + 1) - d)
            for i in range(first, len(prices))
        )
    return max(0, -(-score // SCALE))


def price_bound(p: Scheduling, clock, bins=48):
    """Search in floating point. Publish only the independently replayed integer bound."""
    jobs = work(p)
    end = min(
        p.horizon,
        max(j.release for j in jobs) + ceil(sum(j.duration for j in jobs) / len(p.machines)),
    )
    width = max(1, ceil(end / bins))
    n = min(bins, ceil(end / width))
    cap = np.asarray(capacities(p, width, n), dtype=float)
    length, release, due, weight = np.asarray(jobs, dtype=float).T
    left = width * np.arange(n + 1)
    earliest = np.maximum((release + length)[:, None], left + 1)
    penalty = weight[:, None] * np.maximum(0, earliest - due[:, None])
    penalty[:, :n][release[:, None] >= left[1:]] = np.inf
    index = np.arange(len(jobs))
    best = 0.0
    selected = np.zeros(n + 1)
    # Several decreasing price curves seed the nonsmooth dual. Then update
    # cumulative scarcity with projected normalized subgradient steps.
    rate = np.median(weight / length)
    for power in (1, 2, 3):
        basis = rate * end / power * (1 - left / (n * width)) ** power
        for factor in (0.45, 0.8, 1.25, 2.0):
            prices = basis * factor
            val = np.min(penalty + length[:, None] * prices, axis=1).sum() - prices[:-1] @ cap
            if val > best:
                best, selected = val, prices
    prices = selected.copy()
    for step in range(30):
        if not clock.left():
            break
        reduced = penalty + length[:, None] * prices
        choice = np.argmin(reduced, axis=1)
        value = reduced[index, choice].sum() - prices[:-1] @ cap
        if value > best:
            best, selected = value, prices.copy()
        gradient = np.bincount(choice, weights=length, minlength=n + 1)[:-1] - cap
        # Parameterize prices by marginal differences. This smooths jumps
        # caused by all jobs selecting the same cheapest time bucket.
        direction = np.cumsum(gradient)
        norm = np.abs(direction).max()
        if not norm:
            break
        slopes = np.maximum(
            0, prices[:-1] - prices[1:] + direction * (width * rate / (norm * (step + 2) ** 0.6))
        )
        prices[:-1] = np.cumsum(slopes[::-1])[::-1]
    proof = PriceProof(
        width=width,
        prices=tuple(min(10**9, max(0, round(float(x) * SCALE))) for x in selected[:-1]),
    )
    return verify_prices(p, proof), proof
