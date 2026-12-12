"""Generate employee rosters with daily templates, breaks and skill coverage."""

from collections import defaultdict
from itertools import pairwise
from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import Contract, Id, Positive, Units, unique
from .industrial import Case, minimize, require, safe
from .run import Budget
from .scheduling import Window


class LaborPolicy(Contract):
    rest: Units = 0
    max_consecutive: Positive = 6
    rolling_days: Positive = 7
    rolling_minutes: Positive = 10080
    shifts_per_day: Positive = 1
    break_after: Units = 1440
    break_minutes: Units = 0


class Person(Contract):
    id: Id
    skills: tuple[Id, ...] = Field(min_length=1)
    availability: tuple[Window, ...] = Field(min_length=1)
    minimum: Units = 0
    maximum: Positive
    regular: Units
    rate: Units
    overtime_extra: Units = 0
    avoid: dict[Id, Units] = Field(default_factory=dict)


class Template(Contract):
    id: Id
    starts: tuple[Units, ...] = Field(min_length=1)
    duration: Positive
    pause: Units = 0
    break_offsets: tuple[Units, ...] = ()
    days: tuple[Units, ...] | None = None


class Demand(Window):
    skill: Id
    count: Positive


class Shift(Contract):
    person: Id
    template: Id
    skill: Id
    start: Units
    end: Positive
    break_start: Units | None = None

    def spans(self, pause):
        if self.break_start is None:
            return [(self.start, self.end)]
        return [(self.start, self.break_start), (self.break_start + pause, self.end)]


class RosterPlan(Contract):
    shifts: tuple[Shift, ...]


class Roster(Case):
    task: Literal["roster"]
    days: int = Field(strict=True, ge=1, le=366)
    people: tuple[Person, ...] = Field(min_length=1)
    templates: tuple[Template, ...] = Field(min_length=1)
    requirements: tuple[Demand, ...] = Field(min_length=1)
    policy: LaborPolicy = LaborPolicy()
    locked: tuple[Shift, ...] = ()

    @model_validator(mode="after")
    def validate_data(self) -> Self:
        unique([w.id for w in self.people], "employee")
        unique([t.id for t in self.templates], "template")
        horizon = self.days * 1440
        ids = {t.id for t in self.templates}
        for w in self.people:
            unique(list(w.skills), "skill")
            if (
                w.minimum > w.maximum
                or set(w.avoid) - ids
                or any(a.start >= a.end or a.end > horizon for a in w.availability)
            ):
                raise ValueError("Invalid employee preferences, workload or calendar")
        for t in self.templates:
            if len(set(t.starts)) != len(t.starts) or max(t.starts) >= 1440 or t.duration > 1440:
                raise ValueError(
                    "Use distinct start minutes within a day and shifts up to 24 hours"
                )
            if t.days is not None and (
                len(set(t.days)) != len(t.days) or any(d >= self.days for d in t.days)
            ):
                raise ValueError("Invalid template days")
            if (
                bool(t.pause) != bool(t.break_offsets)
                or any(a == 0 or a + t.pause >= t.duration for a in t.break_offsets)
                or len(set(t.break_offsets)) != len(t.break_offsets)
            ):
                raise ValueError("Expected distinct internal break offsets")
        if any(r.start >= r.end or r.end > horizon for r in self.requirements):
            raise ValueError("Invalid coverage period")
        if len(set(self.locked)) != len(self.locked):
            raise ValueError("Duplicate locked shift")
        if any(
            s.person not in {w.id for w in self.people} or s.template not in ids
            for s in self.locked
        ):
            raise ValueError("Unknown locked employee or template")
        safe(
            sum(
                w.maximum * (w.rate + w.overtime_extra)
                + self.days * self.policy.shifts_per_day * max(w.avoid.values(), default=0)
                for w in self.people
            )
        )
        return self

    def candidates(self, w: Person):
        for t in self.templates:
            if t.duration > self.policy.break_after and t.pause < self.policy.break_minutes:
                continue
            for d in range(self.days) if t.days is None else t.days:
                for minute in t.starts:
                    start = 1440 * d + minute
                    end = start + t.duration
                    if not any(a.start <= start and end <= a.end for a in w.availability):
                        continue
                    for offset in t.break_offsets or (None,):
                        for skill in w.skills:
                            yield (
                                Shift(
                                    person=w.id,
                                    template=t.id,
                                    skill=skill,
                                    start=start,
                                    end=end,
                                    break_start=None if offset is None else start + offset,
                                ),
                                t,
                            )

    def optimize(self, clock: Budget):
        m = cp.CpModel()
        options = []
        costs = []
        coverage = defaultdict(lambda: defaultdict(list))
        for w in self.people:
            work = [[] for _ in range(self.days)]
            starts = [[] for _ in range(self.days)]
            duties = []
            for shift, t in self.candidates(w):
                flag = m.new_bool_var("shift")
                options.append((shift, flag))
                duties.append(
                    m.new_optional_fixed_size_interval_var(
                        shift.start, t.duration + self.policy.rest, flag, "duty"
                    )
                )
                starts[shift.start // 1440].append(flag)
                costs.append(w.avoid.get(t.id, 0) * flag)
                for a, b in shift.spans(t.pause):
                    coverage[shift.skill][a].append(flag)
                    coverage[shift.skill][b].append(-flag)
                    for d in range(a // 1440, (b - 1) // 1440 + 1):
                        work[d].append((min(b, 1440 * (d + 1)) - max(a, 1440 * d)) * flag)
            m.add_no_overlap(duties)
            total = m.new_int_var(w.minimum, w.maximum, "paid")
            m.add(total == sum(x for day in work for x in day))
            extra = m.new_int_var(0, w.maximum, "overtime")
            m.add_max_equality(extra, [0, total - w.regular])
            costs.extend([w.rate * total, w.overtime_extra * extra])
            days = []
            for assigned in starts:
                m.add(sum(assigned) <= self.policy.shifts_per_day)
                used = m.new_bool_var("on")
                m.add_max_equality(used, [*assigned, 0])
                days.append(used)
            k = self.policy.max_consecutive
            for d in range(self.days):
                if d + k < self.days:
                    m.add(sum(days[d : d + k + 1]) <= k)
                m.add(
                    sum(x for row in work[d : d + self.policy.rolling_days] for x in row)
                    <= self.policy.rolling_minutes
                )
        for lock in self.locked:
            m.add(sum(flag for shift, flag in options if shift == lock) == 1)
        for r in self.requirements:
            coverage[r.skill][r.start].append(-r.count)
            coverage[r.skill][r.end].append(r.count)
        for events in coverage.values():
            # Carry forward coverage surplus at each endpoint, including break edges.
            surplus = 0
            for t in sorted(events):
                level = m.new_int_var(0, len(self.people), "spare")
                m.add(level == surplus + sum(events[t]))
                surplus = level
        return minimize(
            m,
            sum(costs),
            clock,
            lambda s: RosterPlan(shifts=tuple(a for a, f in options if s.value(f))),
        )

    def audit(self, plan: RosterPlan):
        staff = {w.id: w for w in self.people}
        templates = {t.id: t for t in self.templates}
        by_employee = defaultdict(list)
        spans = defaultdict(list)
        policy = self.policy
        require(all(s in plan.shifts for s in self.locked), "Moved locked shift")
        for s in plan.shifts:
            require(s.person in staff and s.template in templates, "Unknown employee or shift")
            w, t = staff[s.person], templates[s.template]
            day, minute = divmod(s.start, 1440)
            require(
                s.skill in w.skills
                and minute in t.starts
                and s.end - s.start == t.duration
                and (t.days is None or day in t.days),
                "Template mismatch",
            )
            require(
                any(a.start <= s.start < s.end <= a.end for a in w.availability),
                "Availability violation",
            )
            require(
                t.duration <= policy.break_after or t.pause >= policy.break_minutes,
                "Missing required break",
            )
            if t.pause:
                require(
                    s.break_start is not None and s.break_start - s.start in t.break_offsets,
                    "Break violation",
                )
                assert s.break_start is not None
                spans[s.skill].extend([(s.start, s.break_start), (s.break_start + t.pause, s.end)])
            else:
                require(s.break_start is None, "Unexpected break")
                spans[s.skill].append((s.start, s.end))
            by_employee[s.person].append(s)
        cost = 0
        for w in self.people:
            shifts = sorted(by_employee[w.id], key=lambda s: s.start)
            require(
                all(b.start - a.end >= policy.rest for a, b in pairwise(shifts)),
                "Overlap or rest violation",
            )
            total = sum(s.end - s.start - templates[s.template].pause for s in shifts)
            require(w.minimum <= total <= w.maximum, "Workload violation")
            cost += (
                w.rate * total
                + w.overtime_extra * max(0, total - w.regular)
                + sum(w.avoid.get(s.template, 0) for s in shifts)
            )
            streak = 0
            for day in range(self.days):
                count = sum(s.start // 1440 == day for s in shifts)
                streak = streak + 1 if count else 0
                require(
                    count <= policy.shifts_per_day and streak <= policy.max_consecutive,
                    "Shift pattern violation",
                )
                left, right = day * 1440, (day + policy.rolling_days) * 1440

                def overlap(a, b, left=left, right=right):
                    return max(0, min(right, b) - max(left, a))

                minutes = sum(
                    overlap(s.start, s.end)
                    - (
                        overlap(s.break_start, s.break_start + templates[s.template].pause)
                        if s.break_start is not None
                        else 0
                    )
                    for s in shifts
                )
                require(minutes <= policy.rolling_minutes, "Rolling minutes exceeded")
        for skill in {r.skill for r in self.requirements}:
            requirements = [r for r in self.requirements if r.skill == skill]
            boundaries = {x for r in requirements for x in (r.start, r.end)}
            boundaries.update(x for span in spans[skill] for x in span)
            for time in boundaries:
                need = sum(r.count for r in requirements if r.start <= time < r.end)
                require(sum(a <= time < b for a, b in spans[skill]) >= need, "Coverage shortfall")
        return cost
