"""Schedule extensions. Model and checker use independent algorithms."""

from collections import Counter, defaultdict
from itertools import pairwise

from ortools.sat.python import cp_model as cp

from .core import Contract, Id, Units
from .policy import Changeover, Material, Rule, Workforce
from .scheduling import Schedule, ScheduleModel, Scheduling


class Setup(Contract):
    rule: Id
    machine: Id
    start: Units
    end: Units


def workforce(b: ScheduleModel, r: Workforce):
    m = b.model
    intervals = []
    loads = []
    for usage in r.usage:
        op = usage.operation
        start, end = b.starts[op], b.ends[op]
        duration = m.new_int_var(1, 10**9, "work/" + op)
        intervals.append(m.new_interval_var(start, duration, end, r.id + "/" + op))
        loads.append(usage.units)
    for gap in r.absences:
        intervals.append(m.new_fixed_size_interval_var(gap.start, gap.end - gap.start, r.id))
        loads.append(gap.units)
    m.add_cumulative(intervals, loads, r.capacity)


def material(b: ScheduleModel, r: Material):
    # At a shared timestamp CP-SAT combines receipts and withdrawals.
    times = [0, *[v.at for v in r.receipts], *[b.starts[u.operation] for u in r.usage]]
    changes = [r.initial, *[v.units for v in r.receipts], *[-u.units for u in r.usage]]
    b.model.add_reservoir_constraint(
        times, changes, 0, r.initial + sum(v.units for v in r.receipts)
    )


def changeovers(b: ScheduleModel, p: Scheduling, rules: list[Changeover], slots=None):
    # Only selected nodes participate. Time order prevents subtours, and
    # a depot loop allows a machine with no selected operations.
    m = b.model
    costs = []
    durations = {(r.machine, r.before, r.after): r for r in rules}
    for machine in sorted({r.machine for r in rules}):
        operations = [op for k, op in b.selected if k == machine]
        idle = m.new_bool_var(machine + "/idle")
        arcs: list[tuple[int, int, cp.LiteralT]] = [(0, 0, idle)]
        intervals = list(b.timelines[machine])
        for i, op in enumerate(operations, 1):
            flag = b.selected[machine, op]
            m.add_implication(flag, idle.Not())
            arcs.extend(
                [
                    (i, i, flag.Not()),
                    (0, i, m.new_bool_var("first")),
                    (i, 0, m.new_bool_var("last")),
                ]
            )
            for j, nxt in enumerate(operations, 1):
                if i == j:
                    continue
                link = m.new_bool_var("successor")
                arcs.append((i, j, link))
                rule = durations.get((machine, op, nxt))
                if rule is None:
                    m.add(b.ends[op] <= b.starts[nxt]).only_enforce_if(link)
                    continue
                start = m.new_int_var(0, p.horizon, "setup/" + rule.id)
                if slots is not None:
                    slots[rule.id] = (start, link, rule.minutes)
                m.add(start >= b.ends[op]).only_enforce_if(link)
                m.add(start + rule.minutes <= b.starts[nxt]).only_enforce_if(link)
                intervals.append(
                    m.new_optional_fixed_size_interval_var(start, rule.minutes, link, rule.id)
                )
                costs.append(rule.minutes * link)
        m.add_circuit(arcs)
        m.add_no_overlap(intervals)
    b.metrics["setup_minutes"] = sum(costs)


def audit_resources(
    p: Scheduling, plan: Schedule, rules: tuple[Rule, ...]
) -> tuple[list[str], list[Setup]]:
    by_id = {a.operation: a for a in plan.assignments}
    by_machine = defaultdict(list)
    for a in plan.assignments:
        by_machine[a.machine].append(a)
    errors = []
    setups = []
    transitions = {}
    for r in rules:
        events = Counter()
        if isinstance(r, Workforce):
            for gap in r.absences:
                events[gap.start] += gap.units
                events[gap.end] -= gap.units
            for u in r.usage:
                a = by_id[u.operation]
                events[a.start] += u.units
                events[a.end] -= u.units
            busy = 0
            for t in sorted(events):
                busy += events[t]
                if busy > r.capacity:
                    errors.append(f"{r.id} workforce exceeded at {t}")
        elif isinstance(r, Material):
            for receipt in r.receipts:
                events[receipt.at] += receipt.units
            for use in r.usage:
                events[by_id[use.operation].start] -= use.units
            level = r.initial
            for t in sorted(events):
                level += events[t]
                if level < 0:
                    errors.append(f"{r.id} stock negative at {t}")
        elif isinstance(r, Changeover):
            transitions[r.machine, r.before, r.after] = r
    for machine in p.machines:
        ordered = sorted(by_machine[machine.id], key=lambda a: a.start)
        for first, second in pairwise(ordered):
            transition = transitions.get((machine.id, first.operation, second.operation))
            if transition:
                start = first.end
                for gap in sorted(machine.outages, key=lambda w: w.start):
                    if start + transition.minutes <= gap.start:
                        break
                    start = max(start, gap.end)
                end = start + transition.minutes
                if end > second.start:
                    errors.append(f"{transition.id} no contiguous setup slot")
                else:
                    setups.append(
                        Setup(rule=transition.id, machine=machine.id, start=start, end=end)
                    )
    return errors, setups
