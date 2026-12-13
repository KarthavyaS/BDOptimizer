"""Hybrid schedule search and replayable objective bounds."""

from random import Random
from typing import Literal

from pydantic import Field

from .advanced import _search
from .bounds import schedule_bounds
from .core import Contract, Positive, Units, integral
from .dual import price_bound
from .industrial import Solution, require
from .large import backlog_bound, dispatch_large, first_gap, repair, reserve
from .run import Budget
from .scheduling import (
    Assignment,
    Schedule,
    Scheduling,
    build_schedule,
    check_schedule,
    decode_schedule,
)


def place(p, order, penalty, minimum, *, rates=None):
    """Serial schedule generation with a duration bias on machine alternatives."""
    calendar = {m.id: [(o.start, o.end) for o in m.outages] for m in p.machines}
    locks = {a.operation: a for a in p.frozen}
    for lock in p.frozen:
        calendar[lock.machine].append((lock.start, lock.end))
    for slots in calendar.values():
        slots.sort()
    rows = []
    for index in order:
        job = p.jobs[index]
        ready = job.release
        for op in job.operations:
            act = locks.get(op.id)
            if act is None:
                candidates = []
                for c in op.choices:
                    t = first_gap(calendar[c.machine], ready, c.duration)
                    price = 1 if rates is None else rates[c.machine] / 1000
                    candidates.append(
                        (t + penalty * c.duration * price, t + c.duration, t, c.machine)
                    )
                _, end, start, machine = min(candidates)
                if end > p.horizon:
                    return None
                reserve(calendar[machine], start, end, minimum)
                act = Assignment(start=start, end=end, machine=machine, operation=op.id)
            if ready > act.start:
                return None
            rows.append(act)
            ready = act.end
        if job.deadline is not None and ready > job.deadline + job.return_minutes:
            return None
    return Schedule.model_construct(assignments=tuple(rows))


def improve(p, plan, clock):
    """Reinsert complete jobs into checked gaps, retaining only improving moves."""
    locked = {a.operation for a in p.frozen}
    by_id = {a.operation: a for a in plan.assignments}
    calendars = {m.id: [(o.start, o.end) for o in m.outages] for m in p.machines}
    for a in plan.assignments:
        calendars[a.machine].append((a.start, a.end))
    for timeline in calendars.values():
        timeline.sort()
    from bisect import insort

    def score(j):
        end = by_id[j.operations[-1].id].end
        return (
            end if p.objective == "makespan" else j.weight * max(0, end - j.due - j.return_minutes)
        )

    accepted = 0
    for j in sorted(p.jobs, key=score, reverse=True):
        if not clock.left() or score(j) == 0:
            break
        if any(o.id in locked for o in j.operations):
            continue
        original = [by_id[op.id] for op in j.operations]
        for a in original:
            calendars[a.machine].remove((a.start, a.end))
        ready = j.release
        moved = []
        for op in j.operations:
            slots = []
            for c in op.choices:
                t = first_gap(calendars[c.machine], ready, c.duration)
                slots.append((t + c.duration, t, c.machine))
            ready, start, machine = min(slots)
            if ready >= original[-1].end:
                break
            moved.append(Assignment(operation=op.id, start=start, end=ready, machine=machine))
        if len(moved) == len(original):
            accepted += 1
        else:
            moved = original
        for a in moved:
            by_id[a.operation] = a
            insort(calendars[a.machine], (a.start, a.end))
    return Schedule.model_construct(assignments=tuple(by_id.values())), accepted


class QualitySchedule(Contract):
    schema_version: Literal["1.4"]
    task: Literal["quality_schedule"]
    problem: Scheduling
    method: Literal["auto", "exact", "hybrid"] = "auto"
    warm_start: Schedule | None = None
    trials: int = Field(default=12, strict=True, ge=1, le=128)
    window: Units = 120
    max_operations: Positive = 96

    def audit(self, plan: Schedule):
        check = check_schedule(self.problem, plan)
        require(check.passed, " | ".join(check.errors[:4]))
        return check.objective

    def optimize(self, clock: Budget, *, priorities=(), use_critical=False):
        p = self.problem
        size = sum(len(j.operations) for j in p.jobs)
        method = self.method if self.method != "auto" else ("exact" if size <= 120 else "hybrid")
        details = {"algorithm": method, "operation_count": size, "trace": []}
        details["selection"] = (
            "explicit"
            if self.method != "auto"
            else ("at most 120 operations" if size <= 120 else "over 120 operations")
        )
        lower = schedule_bounds(p)[p.objective]
        if p.objective == "weighted_tardiness":
            lower = max(lower, backlog_bound(p))
            details["previous_bound"] = lower
            if size <= 100000 and clock.left():
                bound, proof = price_bound(p, clock)
                details.update(price_bound=bound, proof=proof.model_dump())
                lower = max(lower, bound)
        best = self.warm_start
        cost = self.audit(best) if best else None

        def consider(candidate, tag):
            nonlocal best, cost
            if candidate is None:
                return None
            check = check_schedule(p, candidate)
            if not check.passed:
                return None
            if cost is None or check.objective < cost:
                cost, best = check.objective, candidate
            details["trace"].append({"move": tag, "score": check.objective, "best": cost})
            return check.objective

        minimum = min(c.duration for j in p.jobs for op in j.operations for c in op.choices)
        if clock.left():
            consider(
                dispatch_large(
                    p, "weight" if p.objective == "weighted_tardiness" else "ready", minimum
                ),
                "dispatch",
            )
        details["initial_cost"] = cost
        if method == "exact" and cost != lower and clock.left():
            b = build_schedule(p, (best, cost) if best is not None and cost is not None else None)
            objective = b.metrics[p.objective]
            b.model.add(objective >= lower)
            if cost is not None:
                b.model.add(objective <= cost)
            b.model.minimize(objective)
            from ortools.sat.python import cp_model as cp

            solver, state = _search(b.model, clock.options, clock.deadline)
            if state == cp.INFEASIBLE:
                require(best is None, "Exact solver contradicts incumbent")
                return Solution("INFEASIBLE", details=details)
            if state in (cp.OPTIMAL, cp.FEASIBLE):
                candidate = decode_schedule(p, tuple(solver.value(v) for v in b.values))
                require(
                    consider(candidate, "exact") == integral(solver.objective_value),
                    "Solver objective mismatch",
                )
                lower = max(lower, integral(solver.best_objective_bound))
        if method == "hybrid" and cost != lower:
            rng = Random(clock.options.seed)
            lengths = [
                sum(min(c.duration for c in o.choices) for o in j.operations) for j in p.jobs
            ]
            elite = []
            # Seed random-key crossover with diverse release/due/work priorities.
            seeds = [
                (1, 0, 150, 8),
                (1, 0, 100, 4),
                (1, 0, 250, 12),
                (1, 0, 160, 16),
                (1, 0, 60, 2),
                (0, 1, 120, 8),
                (1, 0, 220, 6),
            ]
            seeds = [*priorities, *seeds]
            for trial in range(self.trials):
                if clock.left() < clock.options.time_limit_seconds * 0.3 or cost == lower:
                    break
                if trial < len(seeds) or not elite:
                    r, d, k, penalty = seeds[trial % len(seeds)]
                    keys = [
                        r * j.release
                        + d * (j.deadline if j.deadline is not None else j.due)
                        + k * lengths[i] / j.weight
                        for i, j in enumerate(p.jobs)
                    ]
                else:
                    _, a, h = elite[0]
                    _, b, g = rng.choice(elite)
                    keys = [
                        (x if rng.random() < 0.7 else y) * rng.uniform(0.95, 1.05)
                        for x, y in zip(a, b, strict=True)
                    ]
                    penalty = max(1, (h + g) * rng.uniform(0.4, 0.7))
                order = sorted(range(len(keys)), key=keys.__getitem__)
                score = consider(
                    place(p, order, penalty, minimum),
                    "priority" if trial < len(seeds) else "crossover",
                )
                if score is not None:
                    elite.append((score, keys, penalty))
                    elite.sort(key=lambda x: x[0])
                    del elite[4:]
            if best and cost != lower and clock.left():
                candidate, accepted = improve(p, best, clock)
                details["earlier_jobs"] = accepted
                consider(candidate, "reinsertion")
            if best and cost != lower and self.window and clock.left():
                critical = None
                if use_critical:
                    from .critical import critical_paths

                    critical = critical_paths(p, best)
                    details["critical_operations"] = len(critical)
                candidate, peak, solved = repair(
                    p, best, clock, self.window, self.max_operations, critical=critical
                )
                details.update(max_window_operations=peak, improved_windows=solved)
                consider(candidate, "cp_sat")
        if best is None or cost is None:
            return Solution(
                "UNKNOWN", bound=lower, details=details, reason="No feasible incumbent in budget"
            )
        ends = {a.operation: a.end for a in best.assignments}
        late = {
            j.id: j.weight * max(0, ends[j.operations[-1].id] - j.return_minutes - j.due)
            for j in p.jobs
        }
        details.update(
            late_jobs=sum(bool(t) for t in late.values()),
            total_weighted_lateness=sum(late.values()),
            makespan=max(ends.values()),
        )
        details["largest_late_costs"] = sorted(
            ((k, v) for k, v in late.items() if v), key=lambda t: -t[1]
        )[:10]
        return Solution("OPTIMAL" if cost == lower else "FEASIBLE", best, cost, lower, details)
