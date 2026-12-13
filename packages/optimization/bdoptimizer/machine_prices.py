"""Separable machine/time capacity prices with exact integer certificates."""

import numpy as np
from pydantic import Field

from .core import Contract, Units
from .industrial import require
from .lagrangian import ChainProof

S = 1000


class MachineProof(Contract):
    time: ChainProof
    factors: tuple[Units, ...] = Field(min_length=1)


def arrays(p, proof):
    require(p.objective == "weighted_tardiness", "Expected tardiness")
    q = proof.prices
    h = proof.width
    index = {m.id: i for i, m in enumerate(p.machines)}
    capacity = []
    for m in p.machines:
        capacity.append(
            sum(
                price
                * (
                    h
                    - sum(max(0, min(w.end, (i + 1) * h) - max(w.start, i * h)) for w in m.outages)
                )
                for i, price in enumerate(q)
            )
        )
    fixed = {a.operation: a.machine for a in p.frozen}
    rows = []
    machine = []
    duration = []
    offsets = []
    for job in p.jobs:
        lens = [min(c.duration for c in o.choices) for o in job.operations]
        total = sum(lens)
        t = job.release
        for op, d in zip(job.operations, lens, strict=True):
            offsets.append(len(machine))
            for c in op.choices:
                if c.machine == fixed.get(op.id, c.machine):
                    machine.append(index[c.machine])
                    duration.append(c.duration)
            suffix = job.release + total - t - d
            rows.append(
                (
                    total,
                    t,
                    job.release + total,
                    suffix,
                    job.due + job.return_minutes,
                    job.weight * d,
                )
            )
            t += d
    # Bound every intermediate before selecting the vectorized integer evaluator.
    worst = max(row[0] for row in rows) * max(duration) * 4000 * max(1, max(q))
    worst += max(row[5] for row in rows) * (max(row[2] for row in rows) + len(q) * h + 1) * S * S
    if worst >= 2**62:
        return None
    return (
        capacity,
        np.array(rows, dtype=np.int64).T,
        np.array(machine),
        np.array(duration, dtype=np.int64),
        np.array(offsets),
    )


def evaluate(data, proof, factors):
    capacity, rows, machine, duration, offsets = data
    require(
        len(factors) == len(capacity) and all(0 <= v <= 4000 for v in factors),
        "Machine price dimensions or range",
    )
    # For each operation its cheapest effective machine work is independent of
    # the time bucket, since prices factor as machine rate times bucket price.
    effective = np.minimum.reduceat(duration * np.array(factors, dtype=np.int64)[machine], offsets)
    total, ready, earliest, suffix, due, weight = rows
    h = proof.width
    q = np.array([*proof.prices, 0], dtype=np.int64)
    knots = np.arange(len(q), dtype=np.int64) * h
    score = -sum(a * b for a, b in zip(capacity, factors, strict=True))
    for start in range(0, len(total), 2048):
        j = slice(start, start + 2048)
        late = np.maximum(
            0, np.maximum(earliest[j, None], knots + 1 + suffix[j, None]) - due[j, None]
        )
        costs = (total[j] * effective[j])[:, None] * q + late * (weight[j] * S * S)[:, None]
        costs[:, :-1][ready[j, None] >= knots[1:]] = 2**62
        score += sum((costs.min(axis=1) // total[j]).tolist())
    return max(0, -(-score // (S * S)))


def replay_machine(p, certificate):
    data = arrays(p, certificate.time)
    require(data is not None, "Outside machine price integer range")
    return evaluate(data, certificate.time, certificate.factors)


def machine_dual(p, proof, clock):
    data = arrays(p, proof)
    if data is None:
        return None
    capacity, _, machine, duration, offsets = data
    rates = np.full(len(capacity), S, dtype=float)
    best = -1
    chosen = ()
    for step in range(9):
        if step and not clock.left():
            break
        factors = tuple(int(x) for x in np.rint(rates))
        value = evaluate(data, proof, factors)
        if value > best:
            best, chosen = value, factors
        # Projected load balancing. Split ties among equally priced choices.
        work = duration * rates[machine]
        minima = np.minimum.reduceat(work, offsets)
        counts = np.diff(np.append(offsets, len(machine)))
        tied = work == np.repeat(minima, counts)
        shares = tied / np.repeat(np.add.reduceat(tied.astype(int), offsets), counts)
        load = np.bincount(machine, weights=duration * shares, minlength=len(rates))
        rates = np.clip(rates + 60 / (step + 1) ** 0.5 * (load / max(load.mean(), 1) - 1), 0, 4000)
    return best, MachineProof(time=proof, factors=chosen)


def bottlenecks(p, plan):
    end = max(a.end for a in plan.assignments)
    loads = {m.id: 0 for m in p.machines}
    for a in plan.assignments:
        loads[a.machine] += a.end - a.start
    rows = []
    for m in p.machines:
        available = end - sum(max(0, min(end, w.end) - w.start) for w in m.outages)
        rows.append(
            {
                "machine": m.id,
                "busy": loads[m.id],
                "available": available,
                "utilization": loads[m.id] / available if available else 0.0,
            }
        )
    return sorted(rows, key=lambda x: -x["utilization"])[:10]
