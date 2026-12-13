"""Priority dispatch with bounded, non-overlapping CP-SAT repair windows."""

import sqlite3
from bisect import bisect_right, insort
from collections import defaultdict
from heapq import heappop, heappush
from pathlib import Path
from typing import Literal

from ortools.sat.python import cp_model as cp
from pydantic import Field

from .bounds import schedule_bounds
from .core import Positive, Units
from .experience import recall, record
from .industrial import Case, Solution, require
from .run import Budget
from .scheduling import Assignment, Schedule, Scheduling, check_schedule


def first_gap(timeline, ready, length):
    i = bisect_right(timeline, (ready, 10**12))
    if i:
        ready = max(ready, timeline[i - 1][1])
    while i < len(timeline) and ready + length > timeline[i][0]:
        ready = max(ready, timeline[i][1])
        i += 1
    return ready


def reserve(timeline, start, end, minimum):
    # Adjacent busy runs can also absorb gaps too small for ANY eligible operation.
    pos = bisect_right(timeline, (start, 10**12))
    left = pos
    if pos and start - timeline[pos - 1][1] < minimum:
        left -= 1
        start = timeline[left][0]
    if pos < len(timeline) and timeline[pos][0] - end < minimum:
        end = timeline[pos][1]
        pos += 1
    timeline[left:pos] = [(start, end)]


def dispatch_large(p: Scheduling, policy: str, minimum=None):
    calendar = {m.id: sorted((w.start, w.end) for w in m.outages) for m in p.machines}
    locks = {a.operation: a for a in p.frozen}
    for a in p.frozen:
        insort(calendar[a.machine], (a.start, a.end))
    if minimum is None:
        minimum = min(c.duration for j in p.jobs for op in j.operations for c in op.choices)
    queue = []
    plan = []
    remaining = [sum(min(c.duration for c in op.choices) for op in j.operations) for j in p.jobs]

    def push(i, k, ready):
        job = p.jobs[i]
        due = job.deadline if job.deadline is not None else job.due
        if policy == "slack":
            key = (due - ready - remaining[i], ready)
        elif policy == "weight":
            key = (remaining[i] / job.weight, due, ready)
        elif policy == "due":
            key = (due, ready)
        else:
            key = (ready, due)
        heappush(queue, (key, i, k, ready))

    for i, j in enumerate(p.jobs):
        push(i, 0, j.release)
    while queue:
        _, i, k, ready = heappop(queue)
        job = p.jobs[i]
        op = job.operations[k]
        a = locks.get(op.id)
        if a is None:
            choices = []
            for c in op.choices:
                start = first_gap(calendar[c.machine], ready, c.duration)
                choices.append((start + c.duration, start, c.machine))
            end, start, machine = min(choices)
            if end > p.horizon:
                return None
            reserve(calendar[machine], start, end, minimum)
            a = Assignment(operation=op.id, machine=machine, start=start, end=end)
        if a.start < ready:
            return None
        plan.append(a)
        remaining[i] -= min(c.duration for c in op.choices)
        if k + 1 < len(job.operations):
            push(i, k + 1, a.end)
    return Schedule.model_construct(assignments=tuple(plan))


def repair(p: Scheduling, plan: Schedule, clock: Budget, width: int, cap: int, *, critical=None):
    # Intervals that cross a window boundary stay fixed. Every free interval
    # is fully contained in a single window, so adjacent repairs cannot collide.
    groups = defaultdict(list)
    pinned = {a.operation for a in p.frozen}
    indexed = {a.operation: a for a in plan.assignments}
    for j in p.jobs:
        for k, op in enumerate(j.operations):
            a = indexed[op.id]
            if a.operation not in pinned and a.start // width == (a.end - 1) // width:
                groups[a.start // width].append((j, k))
    # Reserve a comparable amount of work per window even on dense instances.
    # The rate is a heuristic for choosing a neighborhood, never a proof bound.
    cap = min(cap, max(8, int(180 * clock.left() / max(1, len(groups)))))
    free = set()

    def urgency(pair):
        job, k = pair
        end = indexed[job.operations[-1].id].end
        if p.objective == "makespan":
            return (-end, -k)
        return (-job.weight * max(0, end - job.return_minutes - job.due), -k)

    for group in groups.values():
        if critical is not None:
            group.sort(
                key=lambda pair: (
                    critical.get(pair[0].operations[pair[1]].id, len(indexed)),
                    urgency(pair),
                )
            )
        elif len(group) > cap and p.objective == "weighted_tardiness":
            group.sort(key=urgency)
        for j, k in group[:cap]:
            free.add(j.operations[k].id)
    fixed = {m.id: [(w.start, w.end) for w in m.outages] for m in p.machines}
    for a in plan.assignments:
        if a.operation not in free:
            fixed[a.machine].append((a.start, a.end))
    for rows in fixed.values():
        rows.sort()
    peak = solved = 0
    for index, bucket in enumerate(sorted(groups, reverse=True)):
        if not clock.left():
            break
        left = bucket * width
        right = min(p.horizon, left + width)
        batch = groups[bucket][:cap]
        if p.objective == "weighted_tardiness" and not any(
            k == len(j.operations) - 1
            and indexed[j.operations[k].id].end > j.due + j.return_minutes
            for j, k in batch
        ):
            continue
        peak = max(peak, len(batch))
        model = cp.CpModel()
        variables = {}
        timelines = defaultdict(list)
        penalty = []
        ends = []
        for j, k in batch:
            op = j.operations[k]
            old = indexed[op.id]
            earliest = max(left, j.release)
            latest = right
            if k and j.operations[k - 1].id not in free:
                earliest = max(earliest, indexed[j.operations[k - 1].id].end)
            if k + 1 < len(j.operations) and j.operations[k + 1].id not in free:
                latest = min(latest, indexed[j.operations[k + 1].id].start)
            start = model.new_int_var(earliest, latest, "start")
            end = model.new_int_var(earliest, latest, "end")
            flags = {}
            for choice in op.choices:
                if (
                    choice.machine != old.machine
                    and first_gap(fixed[choice.machine], earliest, choice.duration)
                    + choice.duration
                    > latest
                ):
                    continue
                flag = model.new_bool_var("machine")
                flags[choice.machine] = flag
                timelines[choice.machine].append(
                    model.new_optional_interval_var(start, choice.duration, end, flag, "op")
                )
                model.add_hint(flag, int(choice.machine == old.machine))
            model.add_exactly_one(list(flags.values()))
            model.add_hint(start, old.start)
            model.add_hint(end, old.end)
            variables[op.id] = (start, end, flags)
            ends.append(end)
            if k == len(j.operations) - 1:
                if j.deadline is not None:
                    model.add(end <= j.deadline + j.return_minutes)
                late = model.new_int_var(0, p.horizon, "late")
                model.add_max_equality(late, [0, end - j.due - j.return_minutes])
                penalty.append(late * j.weight)
        for j, k in batch:
            start, end, _ = variables[j.operations[k].id]
            if k:
                prev = j.operations[k - 1].id
                model.add(start >= (variables[prev][1] if prev in variables else indexed[prev].end))
            if k + 1 < len(j.operations):
                nxt = j.operations[k + 1].id
                if nxt not in variables:
                    model.add(end <= indexed[nxt].start)
        for machine, intervals in timelines.items():
            rows = fixed[machine]
            pos = max(0, bisect_right(rows, (left, 10**12)) - 1)
            while pos < len(rows) and rows[pos][0] < right:
                a, b = rows[pos]
                if b > left:
                    intervals.append(model.new_fixed_size_interval_var(a, b - a, "blocked"))
                pos += 1
            model.add_no_overlap(intervals)
        if p.objective == "makespan":
            objective = model.new_int_var(left, right, "finish")
            model.add_max_equality(objective, ends)
            before = max(indexed[op].end for op in variables)
        else:
            if not penalty:
                continue
            objective = sum(penalty)
            before = sum(
                j.weight * max(0, indexed[j.operations[k].id].end - j.return_minutes - j.due)
                for j, k in batch
                if k == len(j.operations) - 1
            )
        if before == 0:
            continue
        model.add(objective < before)
        model.minimize(objective)
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = clock.options.seed
        seconds = clock.left() / (len(groups) - index)
        if seconds <= 0:
            break
        solver.parameters.max_time_in_seconds = seconds
        state = solver.solve(model)
        if state == cp.MODEL_INVALID:
            raise RuntimeError(solver.solution_info())
        if state in (cp.OPTIMAL, cp.FEASIBLE):
            solved += 1
            for oid, (start, end, flags) in variables.items():
                machine = next(key for key, flag in flags.items() if solver.value(flag))
                indexed[oid] = Assignment(
                    operation=oid, machine=machine, start=solver.value(start), end=solver.value(end)
                )
    return Schedule.model_construct(assignments=tuple(indexed.values())), peak, solved


class LargeSchedule(Case):
    task: Literal["large_schedule"]
    problem: Scheduling
    window: Units = 0
    max_operations: Positive = 160
    trials: int = Field(default=4, strict=True, ge=1, le=4)
    warm_start: Schedule | None = None

    def audit(self, plan: Schedule) -> int:
        check = check_schedule(self.problem, plan)
        require(check.passed, " | ".join(check.errors[:4]))
        return check.objective

    def optimize(self, clock: Budget, memory: Path | None = None):
        p = self.problem
        count = sum(len(j.operations) for j in p.jobs)
        family = f"v4/{p.objective}/{count.bit_length()}/{len(p.machines).bit_length()}"
        key = digest_problem(p)
        policies = ["ready", "due", "slack", "weight"]
        trace = {}
        best = cost = None
        cache = "disabled"
        invalid = None

        def consider(candidate):
            nonlocal best, cost
            if candidate is None:
                return None
            check = check_schedule(p, candidate)
            if not check.passed:
                return None
            if cost is None or check.objective < cost:
                cost, best = check.objective, candidate
            return check.objective

        if self.warm_start is not None and consider(self.warm_start) is None:
            raise ValueError("Warm start fails schedule checks")
        if memory is not None:
            try:
                cached, order = recall(memory, key, family)
                policies.sort(key=lambda x: order.index(x) if x in order else len(order))
                cache = "miss"
                if cached:
                    try:
                        valid = consider(Schedule.model_validate_json(cached)) is not None
                    except ValueError:
                        valid = False
                    cache = "hit" if valid else "rejected"
                    if not valid:
                        invalid = cached
            except sqlite3.Error:
                cache = "unavailable"
        upper = cost
        lower = schedule_bounds(p)[p.objective]
        if p.objective == "weighted_tardiness":
            lower = max(lower, backlog_bound(p))
        minimum = min(c.duration for j in p.jobs for op in j.operations for c in op.choices)
        for name in policies[: self.trials]:
            if not clock.left() or cost == lower:
                break
            value = consider(dispatch_large(p, name, minimum))
            if value is not None:
                trace[name] = value
        if best is None or cost is None:
            return Solution("UNKNOWN", reason="No feasible dispatch found")
        peak = improved = 0
        if self.window and clock.left() and cost > lower:
            candidate, peak, improved = repair(p, best, clock, self.window, self.max_operations)
            self.audit(candidate)
            consider(candidate)
        if memory is not None and cache != "unavailable":
            try:
                record(memory, key, family, cost, best.model_dump_json(), trace, invalid)
            except sqlite3.Error:
                cache = "write_failed"
        return Solution(
            "OPTIMAL" if lower == cost else "FEASIBLE",
            best,
            cost,
            lower,
            {
                "operations": count,
                "cache": cache,
                "warm_cost": upper,
                "order": policies,
                "policy_costs": trace,
                "max_window_operations": peak,
                "improved_windows": improved,
            },
        )


def digest_problem(p: Scheduling):
    from hashlib import sha256

    return sha256(p.model_dump_json().encode()).hexdigest()


def backlog_bound(p: Scheduling) -> int:
    """Integrate a lower bound on unfinished weight after each effective due time."""
    from fractions import Fraction

    # Ignore outages. By minute t at most machines*t units can have run.
    # A job unfinished at t can explain at most its minimum processing volume
    # of the deficit. Charging by the largest volume/weight ratio is conservative.
    events = defaultdict(list)
    for j in p.jobs:
        work = sum(min(c.duration for c in op.choices) for op in j.operations)
        events[j.due + j.return_minutes].append((work, j.weight))
    machines = len(p.machines)
    times = sorted(events)
    volume = 0
    largest = Fraction(0)
    bound = Fraction(0)
    for i, t in enumerate(times):
        for work, weight in events[t]:
            volume += work
            largest = max(largest, Fraction(work, weight))
        end = (volume + machines - 1) // machines
        if i + 1 < len(times):
            end = min(end, times[i + 1])
        n = max(0, end - t)
        if n:
            bound += (n * (volume - t * machines) - machines * n * (n - 1) // 2) / largest
    return -(-bound.numerator // bound.denominator)
