"""Necessary bounds for nonpreemptive chains. Ignore setups and secondary resources."""

from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .scheduling import Scheduling


def schedule_bounds(p: "Scheduling") -> dict[str, int]:
    outages = {m.id: sorted((w.start, w.end) for w in m.outages) for m in p.machines}
    fixed = {a.operation: a for a in p.frozen}
    forced = Counter()
    work = late = finish = 0
    prefix = Counter()
    for job in p.jobs:
        ready = job.release
        for op in job.operations:
            lock = fixed.get(op.id)
            choices = [c for c in op.choices if lock is None or c.machine == lock.machine]
            if len(choices) == 1:
                forced[choices[0].machine] += choices[0].duration
            duration = min(c.duration for c in choices)
            work += duration
            prefix[job.due + job.return_minutes] += duration
            ends = []
            for c in choices:
                start = max(ready, lock.start if lock else 0)
                for a, b in outages[c.machine]:
                    if start + c.duration <= a:
                        break
                    start = max(start, b)
                ends.append(start + c.duration)
            ready = min(ends)
        late += job.weight * max(0, ready - job.return_minutes - job.due)
        finish = max(finish, ready)

    def available(machine, t):
        return t - sum(max(0, min(b, t) - a) for a, b in outages[machine])

    def capacity(t):
        return sum(available(machine, t) for machine in outages)

    # Work from jobs whose resource release is due by t cannot all fit
    # before t. Each job is a chain so its overrun covers its residual work.
    cumulative = 0
    for t in sorted(prefix):
        cumulative += prefix[t]
        late = max(late, cumulative - capacity(t))
    low, high = finish, max(finish, work + p.horizon)
    while low < high:
        mid = (low + high) // 2
        if capacity(mid) < work or any(available(m, mid) < q for m, q in forced.items()):
            low = mid + 1
        else:
            high = mid
    return {"makespan": low, "weighted_tardiness": late}
