"""Named-worker coverage for processing operations and optional changeovers."""

from collections import defaultdict
from itertools import pairwise
from typing import Literal, Self

from pydantic import Field, model_validator

from .core import Contract, Id, Positive, Units
from .policy import Changeover
from .resources import Setup
from .scheduling import Schedule, ScheduleModel, Window


class Employee(Contract):
    id: Id
    skills: tuple[Id, ...] = Field(min_length=1)
    shifts: tuple[Window, ...] = Field(min_length=1)
    max_minutes: Positive
    rest: Units = 0

    @model_validator(mode="after")
    def valid(self) -> Self:
        windows = sorted((w.start, w.end) for w in self.shifts)
        if any(a >= b for a, b in windows) or any(x[1] > y[0] for x, y in pairwise(windows)):
            raise ValueError("Invalid or overlapping shifts")
        return self


class Need(Contract):
    kind: Literal["operation", "setup"] = "operation"
    target: Id
    skill: Id
    count: Positive = 1


class Duty(Contract):
    kind: Literal["operation", "setup"]
    target: Id
    employee: Id
    skill: Id
    start: Units
    end: Positive


def roster(
    b: ScheduleModel,
    people: tuple[Employee, ...],
    needs: tuple[Need, ...],
    slots: dict,
    history: tuple[Duty, ...],
    now: int,
):
    m = b.model
    calendars = defaultdict(list)
    loads = defaultdict(list)
    selected = []
    locked = {(d.kind, d.target, d.skill, d.employee) for d in history if d.start < now}
    for need in needs:
        if need.kind == "operation":
            start = b.starts[need.target]
            end = b.ends[need.target]
            active = 1
        else:
            start, active, length = slots[need.target]
            end = start + length
        flags = []
        for worker in people:
            if need.skill not in worker.skills:
                continue
            options = []
            for window in worker.shifts:
                chosen = m.new_bool_var("shift")
                m.add(start >= window.start).only_enforce_if(chosen)
                m.add(end <= window.end).only_enforce_if(chosen)
                options.append(chosen)
            assigned = m.new_bool_var("duty")
            m.add(sum(options) == assigned)
            if (need.kind, need.target, need.skill, worker.id) in locked:
                m.add(assigned == 1)
            minutes = m.new_int_var(0, worker.max_minutes, "time")
            m.add(minutes == end - start).only_enforce_if(assigned)
            m.add(minutes == 0).only_enforce_if(assigned.Not())
            calendars[worker.id].append(
                m.new_optional_interval_var(
                    start, minutes + worker.rest, end + worker.rest, assigned, "work"
                )
            )
            loads[worker.id].append(minutes)
            flags.append(assigned)
            selected.append((need, worker.id, assigned, start, end))
        m.add(sum(flags) == need.count * active)
    for worker in people:
        if calendars[worker.id]:
            m.add_no_overlap(calendars[worker.id])
            m.add(sum(loads[worker.id]) <= worker.max_minutes)
    return selected


def verify_crew(
    people: tuple[Employee, ...],
    needs: tuple[Need, ...],
    plan: Schedule,
    duties: tuple[Duty, ...],
    setups: tuple[Setup, ...],
):
    staff = {w.id: w for w in people}
    spans = {("operation", a.operation): (a.start, a.end) for a in plan.assignments}
    spans.update({("setup", s.rule): (s.start, s.end) for s in setups})
    expected = {(r.kind, r.target, r.skill): r.count for r in needs if (r.kind, r.target) in spans}
    intervals = defaultdict(list)
    for d in duties:
        w = staff.get(d.employee)
        k = (d.kind, d.target, d.skill)
        if w is None or d.skill not in w.skills or not expected.get(k):
            raise ArithmeticError("Unknown, unqualified or surplus worker")
        if (d.start, d.end) != spans[d.kind, d.target] or not any(
            s.start <= d.start < d.end <= s.end for s in w.shifts
        ):
            raise ArithmeticError("Duty violates shift or task time")
        intervals[w.id].append((d.start, d.end))
        expected[k] -= 1
    if any(expected.values()):
        raise ArithmeticError("Missing labor coverage")
    for k, spans_w in intervals.items():
        if sum(y - x for x, y in spans_w) > staff[k].max_minutes:
            raise ArithmeticError("Employee time limit exceeded")
        if any(a[1] + staff[k].rest > b[0] for a, b in pairwise(sorted(spans_w))):
            raise ArithmeticError("Employee overlap or rest violation")


def verify_setups(
    actual: tuple[Setup, ...],
    expected: list[Setup],
    plan: Schedule,
    changes: list[Changeover],
    machines,
):
    if sorted(x.rule for x in expected) != sorted(x.rule for x in actual):
        raise ArithmeticError("Setup selection mismatch")
    assignments = {a.operation: a for a in plan.assignments}
    rules = {c.id: c for c in changes}
    blocked = {m.id: m.outages for m in machines}
    for s in actual:
        r = rules[s.rule]
        if (
            s.machine != r.machine
            or s.end - s.start != r.minutes
            or s.start < assignments[r.before].end
            or s.end > assignments[r.after].start
            or any(w.start < s.end and w.end > s.start for w in blocked[s.machine])
        ):
            raise ArithmeticError("Setup duration, position or outage violation")
