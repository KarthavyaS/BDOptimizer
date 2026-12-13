"""Logic-based Benders for flexible machine assignment and sequencing."""

from collections import defaultdict

from ortools.sat.python import cp_model as cp

from .advanced import _search
from .industrial import require
from .scheduling import build_schedule, check_schedule, decode_schedule


def benders(p, clock, lower, plan, cost, iterations):
    master = cp.CpModel()
    makespan = p.objective == "makespan"
    max_cost = p.horizon if makespan else p.horizon * sum(j.weight for j in p.jobs)
    theta = master.new_int_var(0, max_cost, "theta")
    master.add(theta >= lower)
    machine = defaultdict(list)
    fixed = {a.operation: a.machine for a in p.frozen}
    flags = {}
    penalties = []
    for j in p.jobs:
        chain = []
        for op in j.operations:
            alternatives = []
            for c in op.choices:
                x = master.new_bool_var("")
                flags[c.machine, op.id] = x
                if fixed.get(op.id, c.machine) != c.machine:
                    master.add(x == 0)
                alternatives.append(x)
                machine[c.machine].append(x * c.duration)
                chain.append(x * c.duration)
            master.add_exactly_one(alternatives)
        first = j.release + sum(chain)
        master.add(first <= p.horizon)
        if j.deadline is not None:
            master.add(first <= j.deadline + j.return_minutes)
        if makespan:
            master.add(theta >= first)
        else:
            penalty = master.new_int_var(0, p.horizon, "")
            master.add(penalty >= first - j.return_minutes - j.due)
            penalties.append(j.weight * penalty)
    if not makespan:
        master.add(theta >= sum(penalties))
    for m in p.machines:
        load = sum(machine[m.id])
        master.add(load <= p.horizon - sum(o.end - o.start for o in m.outages))
        if makespan:
            master.add(theta >= load)
    master.minimize(theta)
    trace = []
    infeasible = False
    for _ in range(iterations):
        if cost == lower or not clock.left():
            break
        a, status = _search(master, clock.options, clock.deadline)
        if status == cp.INFEASIBLE:
            require(plan is None, "Assignment cuts exclude incumbent")
            infeasible = True
            break
        if status != cp.OPTIMAL:
            break
        lower = max(lower, a.value(theta))
        if cost is not None and lower >= cost:
            break
        chosen = [key for key, x in flags.items() if a.value(x)]
        restricted = build_schedule(p)
        for key in chosen:
            restricted.model.add(restricted.selected[key] == 1)
        restricted.model.minimize(restricted.metrics[p.objective])
        s, state = _search(restricted.model, clock.options, clock.deadline)
        match = [flags[key] for key in chosen]
        if state == cp.INFEASIBLE:
            master.add_bool_or([x.Not() for x in match])
            trace.append({"cut": "infeasible", "lower": lower})
        elif state in (cp.OPTIMAL, cp.FEASIBLE):
            candidate = decode_schedule(p, tuple(s.value(x) for x in restricted.values))
            checked = check_schedule(p, candidate)
            require(checked.passed, "Invalid Benders incumbent")
            value = checked.objective
            if cost is None or value < cost:
                plan, cost = candidate, value
            if state != cp.OPTIMAL:
                break
            # A feasible but interrupted solve supplies no optimality cut.
            master.add(theta >= value).only_enforce_if(match)
            trace.append({"cut": "optimality", "lower": lower, "assignment_cost": value})
        else:
            break
    return plan, cost, lower, trace, infeasible
