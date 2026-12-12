"""Nonpreemptive flexible job shop. All times are minutes from the horizon start."""

import itertools
from bisect import insort
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .bounds import schedule_bounds
from .core import MAX_TOTAL, Check, Contract, Id, Options, Positive, Report, Units, unique
from .solvers import Outcome, run_cp


class Window(Contract):
    start: Units
    end: Positive


class Machine(Contract):
    id: Id
    outages: tuple[Window, ...] = ()


class Choice(Contract):
    machine: Id
    duration: Positive


class Operation(Contract):
    id: Id
    choices: tuple[Choice, ...] = Field(min_length=1)


class Job(Contract):
    id: Id
    release: Units = 0
    due: Units
    deadline: Units | None = None
    weight: Positive = 1
    # The final operation can reserve a vehicle for an entire round trip.
    # Service is complete at delivery, the vehicle is released on return.
    return_minutes: Units = 0
    operations: tuple[Operation, ...] = Field(min_length=1)


class Assignment(Window):
    operation: Id
    machine: Id


class Schedule(Contract):
    assignments: tuple[Assignment, ...]


class Scheduling(Contract):
    problem_type: Literal["scheduling"]
    schema_version: Literal["1.0"] = "1.0"
    horizon: Positive
    objective: Literal["weighted_tardiness", "makespan"] = "weighted_tardiness"
    machines: tuple[Machine, ...] = Field(min_length=1)
    jobs: tuple[Job, ...] = Field(min_length=1)
    frozen: tuple[Assignment, ...] = ()

    @model_validator(mode="after")
    def validate_schedule(self) -> Self:
        unique([m.id for m in self.machines], "machine")
        unique([j.id for j in self.jobs], "job")
        operations = [op for j in self.jobs for op in j.operations]
        unique([op.id for op in operations], "operation")
        unique([a.operation for a in self.frozen], "frozen operation")
        machines = {m.id for m in self.machines}
        for job in self.jobs:
            if any(job.return_minutes >= c.duration for c in job.operations[-1].choices):
                raise ValueError(f"Return must be shorter than final operation on {job.id}")
        for m in self.machines:
            previous = 0
            for w in sorted(m.outages, key=lambda w: w.start):
                if not previous <= w.start < w.end <= self.horizon:
                    raise ValueError(f"Invalid or overlapping outages on {m.id}")
                previous = w.end
        durations = {}
        for op in operations:
            unique([c.machine for c in op.choices], "machine choice")
            for c in op.choices:
                if c.machine not in machines:
                    raise ValueError(f"Unknown machine {c.machine}")
                durations[op.id, c.machine] = c.duration
        for a in self.frozen:
            if durations.get((a.operation, a.machine)) != a.end - a.start:
                raise ValueError(f"Invalid frozen assignment {a.operation}")
        if self.horizon * sum(j.weight for j in self.jobs) > MAX_TOTAL:
            raise ValueError("Schedule objective exceeds safe range")
        return self


class ScheduleResult(Report):
    plan: Schedule | None = None
    objective: Literal["weighted_tardiness", "makespan"]


def dispatch(p: Scheduling) -> tuple[Schedule, int] | None:
    """Place earlier due jobs first, choosing the earliest feasible finish per operation."""
    calendars = {m.id: sorted((w.start, w.end) for w in m.outages) for m in p.machines}
    locked = {a.operation: a for a in p.frozen}
    for fixed in p.frozen:
        insort(calendars[fixed.machine], (fixed.start, fixed.end))
    tasks = []
    for job in sorted(
        p.jobs, key=lambda j: (j.deadline if j.deadline is not None else j.due, j.id)
    ):
        ready = job.release
        for op in job.operations:
            if op.id in locked:
                task = locked[op.id]
            else:
                candidates = []
                for c in op.choices:
                    start = ready
                    for left, right in calendars[c.machine]:
                        if start + c.duration <= left:
                            break
                        start = max(start, right)
                    candidates.append((start + c.duration, start, c.machine))
                end, start, machine = min(candidates)
                if end > p.horizon:
                    return None
                task = Assignment(operation=op.id, machine=machine, start=start, end=end)
                insort(calendars[machine], (start, end))
            tasks.append(task)
            ready = task.end
    plan = Schedule(assignments=tuple(tasks))
    audit = check_schedule(p, plan)
    return (plan, audit.objective) if audit.passed else None


def solve_schedule(
    p: Scheduling, options: Options, baseline: tuple[Schedule, int] | None = None
) -> Outcome:
    for job in p.jobs:
        ready = job.release + sum(min(c.duration for c in op.choices) for op in job.operations)
        latest = min(
            p.horizon, job.deadline + job.return_minutes if job.deadline is not None else p.horizon
        )
        if ready > latest:
            return Outcome(
                "INFEASIBLE", f"Job {job.id} cannot finish before minute {ready}, limit {latest}"
            )
    built = build_schedule(p, baseline)
    objective = built.metrics[p.objective]
    if baseline:
        built.model.add(objective <= baseline[1])
    built.model.minimize(objective)
    return run_cp(built.model, built.values, options)


@dataclass
class ScheduleModel:
    model: cp.CpModel
    values: list[cp.IntVar]
    metrics: dict[str, cp.LinearExpr | int]
    starts: dict[str, cp.IntVar]
    ends: dict[str, cp.IntVar]
    selected: dict[tuple[str, str], cp.IntVar]
    timelines: dict[str, list[cp.IntervalVar]]


def build_schedule(
    p: Scheduling, baseline: tuple[Schedule, int] | None = None, *, advanced: bool = False
) -> ScheduleModel:
    m = cp.CpModel()
    starts, ends, selected = {}, {}, {}
    late_jobs = []
    timelines: dict[str, list[cp.IntervalVar]] = defaultdict(list)
    for machine in p.machines:
        for gap in machine.outages:
            timelines[machine.id].append(
                m.new_fixed_size_interval_var(gap.start, gap.end - gap.start, "outage")
            )
    locked = {a.operation: a for a in p.frozen}
    hints = {a.operation: a for a in baseline[0].assignments} if baseline else {}
    values = []
    completions = []
    costs = []
    for job in p.jobs:
        latest = min(
            p.horizon, job.deadline + job.return_minutes if job.deadline is not None else p.horizon
        )
        if job.release > latest:
            m.add(False)
            latest = job.release
        previous = job.release
        for op in job.operations:
            start = m.new_int_var(job.release, latest, op.id + "/start")
            end = m.new_int_var(job.release, latest, op.id + "/end")
            starts[op.id], ends[op.id] = start, end
            m.add(start >= previous)
            presence = []
            for c in op.choices:
                chosen = m.new_bool_var(op.id + "/" + c.machine)
                interval = m.new_optional_interval_var(start, c.duration, end, chosen, op.id)
                timelines[c.machine].append(interval)
                selected[c.machine, op.id] = chosen
                presence.append(chosen)
                if op.id in locked and locked[op.id].machine == c.machine:
                    m.add(chosen == 1)
                    m.add(start == locked[op.id].start)
            m.add_exactly_one(presence)
            if hint := hints.get(op.id):
                m.add_hint(start, hint.start)
                m.add_hint(end, hint.end)
                for c, flag in zip(op.choices, presence, strict=True):
                    m.add_hint(flag, int(c.machine == hint.machine))
            previous = end
            values.extend([start, end, *presence])
        completions.append(previous)
        if advanced or p.objective == "weighted_tardiness":
            late = m.new_int_var(0, p.horizon, job.id + "/late")
            m.add_max_equality(late, [0, previous - job.return_minutes - job.due])
            costs.append(job.weight * late)
            if advanced:
                flag = m.new_bool_var(job.id + "/missed")
                m.add(late >= 1).only_enforce_if(flag)
                m.add(late == 0).only_enforce_if(flag.Not())
                late_jobs.append(flag)
    for timeline in timelines.values():
        m.add_no_overlap(timeline)
    metrics = {}
    if advanced or p.objective == "makespan":
        finish = m.new_int_var(0, p.horizon, "makespan")
        m.add_max_equality(finish, completions)
        metrics["makespan"] = finish
    if costs:
        metrics["weighted_tardiness"] = sum(costs)
    if advanced:
        metrics["completion_sum"] = sum(completions)
        metrics["late_jobs"] = sum(late_jobs)
    for name, bound in schedule_bounds(p).items():
        if name in metrics and bound:
            m.add(metrics[name] >= bound)
    return ScheduleModel(m, values, metrics, starts, ends, selected, timelines)


def decode_schedule(p: Scheduling, values: tuple[int, ...]) -> Schedule:
    assignments = []
    index = 0
    for j in p.jobs:
        for op in j.operations:
            start, end = values[index : index + 2]
            index += 2
            selected = values[index : index + len(op.choices)]
            index += len(op.choices)
            if selected.count(1) != 1 or any(v not in (0, 1) for v in selected):
                raise ValueError(f"Invalid machine selection for {op.id}")
            assignments.append(
                Assignment(
                    operation=op.id,
                    machine=op.choices[selected.index(1)].machine,
                    start=start,
                    end=end,
                )
            )
    if index != len(values):
        raise ValueError("Unexpected decision vector length")
    return Schedule(assignments=tuple(assignments))


def check_schedule(p: Scheduling, plan: Schedule, claimed: int | None = None) -> Check:
    errors = []
    assignments = {a.operation: a for a in plan.assignments}
    if len(assignments) != len(plan.assignments):
        errors.append("Duplicate operation")
    for a in p.frozen:
        if assignments.get(a.operation) != a:
            errors.append(f"Moved frozen operation {a.operation}")
    timeline = {m.id: [(w.start, w.end) for w in m.outages] for m in p.machines}
    late = finish = 0
    for j in p.jobs:
        ready = j.release
        for op in j.operations:
            a = assignments.pop(op.id, None)
            if a is None:
                errors.append(f"Missing operation {op.id}")
                continue
            if a.start < ready or a.end > p.horizon:
                errors.append(f"Timing violation on {op.id}")
            durations = {c.machine: c.duration for c in op.choices}
            if durations.get(a.machine) != a.end - a.start:
                errors.append(f"Invalid machine or duration on {op.id}")
            else:
                timeline[a.machine].append((a.start, a.end))
            ready = a.end
        delivered = ready - j.return_minutes
        if j.deadline is not None and delivered > j.deadline:
            errors.append(f"Missed hard deadline for {j.id}")
        late += j.weight * max(0, delivered - j.due)
        finish = max(finish, ready)
    errors.extend(f"Unknown operation {op}" for op in assignments)
    for machine, intervals in timeline.items():
        intervals.sort()
        if any(a[1] > b[0] for a, b in itertools.pairwise(intervals)):
            errors.append(f"Overlap on {machine}")
    objective = late if p.objective == "weighted_tardiness" else finish
    if claimed is not None and objective != claimed:
        errors.append("Schedule objective mismatch")
    return Check(errors=tuple(errors), objective=objective)
