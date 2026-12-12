"""Constraint-aware LNS, adaptive destroy/repair, and rolling commitments."""

from random import Random
from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import model_validator

from .advanced_models import measure
from .bounds import schedule_bounds
from .core import MAX_TOTAL, Contract, Positive, Units, unique
from .crew import Duty, Employee, Need, roster, verify_crew, verify_setups
from .dispatch_staff import staffed_dispatch
from .policy import Changeover, Limit, Material, PlanningSpec, Rule, Workforce
from .resources import Setup, changeovers, material, workforce
from .run import Budget, Request
from .scheduling import Schedule, Scheduling, build_schedule, decode_schedule, dispatch


class StaffedPlan(Contract):
    schedule: Schedule
    duties: tuple[Duty, ...] = ()
    setups: tuple[Setup, ...] = ()


class Search(Request):
    task: Literal["schedule_search"]
    problem: Scheduling
    constraints: tuple[Rule, ...] = ()
    employees: tuple[Employee, ...] = ()
    needs: tuple[Need, ...] = ()
    previous: StaffedPlan | None = None
    now: Units = 0
    method: Literal["exact", "lns", "alns", "rolling"] = "alns"
    iterations: Positive = 12
    neighborhood: Positive = 12
    window: Positive | None = None
    lookahead: Units = 0
    profile: Literal["default", "linear", "fast", "auto"] = "default"

    def spec(self):
        return PlanningSpec(
            schema_version="1.1",
            problem=self.problem,
            objectives=(self.problem.objective,),
            constraints=self.constraints,
        )

    @model_validator(mode="after")
    def valid(self) -> Self:
        self.spec()
        if (self.window is not None) != (self.method == "rolling") or (
            self.lookahead and not self.window
        ):
            raise ValueError("Only rolling search requires window and accepts lookahead")
        if self.now >= self.problem.horizon:
            raise ValueError("Recovery time outside horizon")
        unique([w.id for w in self.employees], "employee")
        ops = {o.id for j in self.problem.jobs for o in j.operations}
        setup_ids = {r.id for r in self.constraints if isinstance(r, Changeover)}
        if len({(n.kind, n.target, n.skill) for n in self.needs}) != len(self.needs):
            raise ValueError("Duplicate staffing requirement")
        for n in self.needs:
            if n.target not in (ops if n.kind == "operation" else setup_ids):
                raise ValueError("Unknown staffing target")
        if self.previous:
            assignments = self.previous.schedule.assignments
            unique([a.operation for a in assignments], "previous operation")
            unique([s.rule for s in self.previous.setups], "previous setup")
            if any(a.operation not in ops or a.end <= a.start for a in assignments):
                raise ValueError("Invalid previous operation")
            if any(s.rule not in setup_ids or s.end <= s.start for s in self.previous.setups):
                raise ValueError("Invalid previous setup")
            if len(set(self.previous.duties)) != len(self.previous.duties):
                raise ValueError("Repeated historical duty")
            started = Schedule(assignments=tuple(a for a in assignments if a.start < self.now))
            try:
                verify_crew(
                    self.employees,
                    self.needs,
                    started,
                    tuple(d for d in self.previous.duties if d.start < self.now),
                    tuple(s for s in self.previous.setups if s.start < self.now),
                )
            except ArithmeticError as exc:
                raise ValueError(f"Inconsistent duty history: {exc}") from exc
        if any(isinstance(r, Limit) and r.relaxation for r in self.constraints):
            raise ValueError("Use 1.1 for relaxation proposals")
        return self


def verify_search(req: Search, plan: StaffedPlan) -> tuple[int, int]:
    metrics, expected, _ = measure(req.spec(), plan.schedule)
    verify_setups(
        plan.setups,
        expected,
        plan.schedule,
        [r for r in req.constraints if isinstance(r, Changeover)],
        req.problem.machines,
    )
    verify_crew(req.employees, req.needs, plan.schedule, plan.duties, plan.setups)
    old = req.previous or StaffedPlan(schedule=Schedule(assignments=()))
    for before, after in (
        (old.schedule.assignments, plan.schedule.assignments),
        (old.duties, plan.duties),
        (old.setups, plan.setups),
    ):
        if {x.model_dump_json() for x in before if x.start < req.now} != {
            x.model_dump_json() for x in after if x.start < req.now
        }:
            raise ArithmeticError("History was changed")
    previous = {a.operation: a for a in old.schedule.assignments}
    changes = sum(
        a.operation in previous and previous[a.operation] != a for a in plan.schedule.assignments
    )
    return metrics[req.problem.objective], changes


def neighborhoods(p: Scheduling, plan: Schedule, kind: str, size: int, rng: Random):
    tasks = list(plan.assignments)
    rng.shuffle(tasks)
    if kind == "machine":
        machine = tasks[0].machine
        tasks.sort(key=lambda x: x.machine != machine)
    elif kind == "late":
        end = {a.operation: a.end for a in tasks}
        score = {
            op.id: max(0, end[j.operations[-1].id] - j.return_minutes - j.due) * j.weight
            for j in p.jobs
            for op in j.operations
        }
        tasks.sort(key=lambda x: -score[x.operation])
    elif kind == "nearby":
        pivot = tasks[0].start
        tasks.sort(key=lambda x: abs(x.start - pivot))
    return {a.operation for a in tasks[:size]}


def solve_search(req: Search, clock: Budget):
    p = req.problem
    old = req.previous or StaffedPlan(schedule=Schedule(assignments=()))
    prior = {a.operation: a for a in old.schedule.assignments}
    baseline = dispatch(p)
    b = build_schedule(p, baseline, advanced=any(isinstance(r, Limit) for r in req.constraints))
    m = b.model
    slots = {}
    changeovers(b, p, [r for r in req.constraints if isinstance(r, Changeover)], slots)
    for rule in req.constraints:
        if isinstance(rule, Material):
            material(b, rule)
        elif isinstance(rule, Workforce):
            workforce(b, rule)
        elif isinstance(rule, Limit):
            m.add(b.metrics[rule.metric] <= rule.maximum)
    staff = roster(b, req.employees, req.needs, slots, old.duties, req.now)

    def pin(model, a):
        flag = b.selected.get((a.machine, a.operation))
        if flag is None:
            model.add(False)
        else:
            model.add(flag == 1)
            model.add(b.starts[a.operation] == a.start)
            model.add(b.ends[a.operation] == a.end)

    changes = []
    for op, start in b.starts.items():
        prev = prior.get(op)
        if prev and prev.start < req.now:
            pin(m, prev)
            continue
        m.add(start >= req.now)
        if prev:
            same = []
            for expr, value in [(start, prev.start), (b.ends[op], prev.end)]:
                flag = m.new_bool_var("same")
                m.add(expr == value).only_enforce_if(flag)
                m.add(expr != value).only_enforce_if(flag.Not())
                same.append(flag)
            same.append(b.selected.get((prev.machine, op), 0))
            unchanged = m.new_bool_var("unchanged")
            m.add_min_equality(unchanged, same)
            changes.append(1 - unchanged)
    historic = {s.rule: s for s in old.setups if s.start < req.now}
    for rule, (start, active, duration) in slots.items():
        if rule in historic:
            m.add(active == 1)
            m.add(start == historic[rule].start)
        else:
            m.add(start >= req.now).only_enforce_if(active)
    scale = len(changes) + 1
    if scale * p.horizon * sum(j.weight for j in p.jobs) > MAX_TOTAL:
        raise ValueError("Rescale schedule before adding stability penalties")
    primary = b.metrics[p.objective]
    m.minimize(primary * scale + sum(changes))
    rules = {r.id: r for r in req.constraints if isinstance(r, Changeover)}

    def decode(solver):
        plan = decode_schedule(p, tuple(solver.value(x) for x in b.values))
        duties = tuple(
            Duty(
                kind=n.kind,
                target=n.target,
                employee=w,
                skill=n.skill,
                start=solver.value(start),
                end=solver.value(end),
            )
            for n, w, flag, start, end in staff
            if solver.value(flag)
        )
        setups = tuple(
            Setup(
                rule=key,
                machine=rules[key].machine,
                start=solver.value(start),
                end=solver.value(start) + d,
            )
            for key, (start, active, d) in slots.items()
            if solver.value(active)
        )
        candidate = StaffedPlan(schedule=plan, duties=duties, setups=setups)
        score = verify_search(req, candidate)
        if score != (solver.value(primary), solver.value(sum(changes))):
            raise ArithmeticError("Independent schedule score mismatch")
        return candidate, score

    rng = Random(clock.options.seed)
    weights = dict.fromkeys(["random", "machine", "late", "nearby"], 1.0)
    trace = []
    best = None
    score = None
    proven = False
    impossible = False
    if old.schedule.assignments or (not req.needs and not rules):
        for candidate in [old, StaffedPlan(schedule=baseline[0]) if baseline else None]:
            if candidate is None or not candidate.schedule.assignments:
                continue
            try:
                candidate_score = verify_search(req, candidate)
            except (ArithmeticError, ValueError):
                continue
            if score is None or candidate_score < score:
                best, score = candidate, candidate_score
    if req.needs and not rules and not p.frozen and not prior and clock.left():
        seed = staffed_dispatch(req)
        if seed:
            candidate = StaffedPlan(schedule=seed[0], duties=seed[1])
            try:
                candidate_score = verify_search(req, candidate)
            except (ArithmeticError, ValueError):
                pass
            else:
                best, score = candidate, candidate_score
    if best and req.needs:
        m.clear_hints()
        for a in best.schedule.assignments:
            m.add_hint(b.starts[a.operation], a.start)
            m.add_hint(b.ends[a.operation], a.end)
            m.add_hint(b.selected[a.machine, a.operation], 1)
        selected = {(d.kind, d.target, d.skill, d.employee) for d in best.duties}
        for need, person, flag, _, _ in staff:
            m.add_hint(flag, int((need.kind, need.target, need.skill, person) in selected))
    initial = score
    lower = schedule_bounds(p)[p.objective]

    def attempt(model, kind, seconds, profile, restricted):
        nonlocal best, score, proven, impossible, lower
        solver = cp.CpSolver()
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = (clock.options.seed + len(trace)) % (2**31)
        if profile == "fast":
            solver.parameters.linearization_level = 0
        if profile == "linear":
            solver.parameters.linearization_level = 2
        limit = min(seconds, clock.left())
        if limit <= 0:
            return False
        solver.parameters.max_time_in_seconds = limit
        status = solver.solve(model)
        improved = False
        trial = None
        if status == cp.MODEL_INVALID:
            raise RuntimeError(solver.solution_info())
        if status in (cp.FEASIBLE, cp.OPTIMAL):
            if not restricted:
                lower = max(lower, int(solver.best_objective_bound) // scale)
            candidate, trial = decode(solver)
            if score is None or trial < score:
                best, score = candidate, trial
                improved = True
            if not restricted and status == cp.OPTIMAL:
                if score != trial:
                    raise ArithmeticError("Optimal schedule contradicts incumbent")
                proven = True
        elif status == cp.INFEASIBLE and not restricted:
            if best is not None:
                raise ArithmeticError("Feasible schedule contradicts solver")
            impossible = True
        trace.append(
            {
                "move": kind,
                "profile": profile,
                "status": solver.status_name(status),
                "score": trial,
                "incumbent": score,
                "restricted": restricted,
                "improved": improved,
            }
        )
        return improved

    profile = req.profile
    proven = score == (lower, 0)
    if profile == "auto" and not proven:
        slice_time = clock.left() / 9
        for name in ("default", "fast", "linear"):
            attempt(m, "tune", slice_time, name, False)
            if proven or impossible:
                break
        viable = [t for t in trace if t["score"] is not None]
        profile = min(viable, key=lambda t: t["score"])["profile"] if viable else "default"
    if not proven and not impossible and (best is None or req.method == "exact"):
        attempt(m, "global", clock.left() * (1 if req.method == "exact" else 0.45), profile, False)
    if best is None and not impossible and clock.left() > 0:
        attempt(m, "retry", clock.left(), "fast" if profile != "fast" else "default", False)
    if best is not None and not impossible and not proven and req.method != "exact":
        passes = (
            req.iterations
            if not req.window
            else (p.horizon - req.now + req.window - 1) // req.window
        )
        stalled = 0
        for i in range(passes):
            if clock.left() <= 0 or proven or score == (lower, 0):
                break
            if req.window:
                kind = "rolling"
                left = req.now + i * req.window
                right = min(p.horizon, left + req.window + req.lookahead)
                free = {a.operation for a in best.schedule.assignments if left <= a.start < right}
                if not free:
                    if all(a.start < left for a in best.schedule.assignments):
                        break
                    continue
                sub = m.clone()
                for op in free:
                    sub.add(b.starts[op] >= left)
                    sub.add(b.starts[op] < right)
                # Preserve crew and setups that have already entered a committed window.
                for need, w, flag, start, _ in staff:
                    already = any(
                        d.employee == w
                        and d.target == need.target
                        and d.kind == need.kind
                        and d.skill == need.skill
                        and d.start < left
                        for d in best.duties
                    )
                    if already:
                        sub.add(flag == 1)
                for k, (start, active, _) in slots.items():
                    done = next((s for s in best.setups if s.rule == k and s.start < left), None)
                    if done:
                        sub.add(active == 1)
                        sub.add(start == done.start)
                    else:
                        sub.add(start >= left).only_enforce_if(active)
            else:
                kind = (
                    "random"
                    if req.method == "lns"
                    else rng.choices(list(weights), list(weights.values()))[0]
                )
                sub = m.clone()
                size = req.neighborhood
                if req.method == "alns":
                    size *= 2 ** min(10, stalled // 3)
                free = neighborhoods(p, best.schedule, kind, size, rng)
            sub.clear_hints()
            if score is not None:
                sub.add(primary * scale + sum(changes) <= score[0] * scale + score[1])
            previous_on_machine = {}
            for a in sorted(best.schedule.assignments, key=lambda a: a.start):
                if a.operation in free:
                    sub.add_hint(b.starts[a.operation], a.start)
                    sub.add_hint(b.ends[a.operation], a.end)
                    sub.add_hint(b.selected[a.machine, a.operation], 1)
                elif req.method == "lns":
                    # Retiming is essential along a critical path. Lock only the
                    # machine and relative sequence of untouched operations.
                    sub.add(b.selected[a.machine, a.operation] == 1)
                    if a.machine in previous_on_machine:
                        sub.add(b.starts[a.operation] >= previous_on_machine[a.machine])
                    previous_on_machine[a.machine] = b.ends[a.operation]
                else:
                    pin(sub, a)
            restricted = bool(req.window) or len(free) < len(b.starts)
            improved = attempt(sub, kind, clock.left() / (passes - i), profile, restricted)
            if req.method == "alns":
                stalled = 0 if improved else stalled + 1
                weights[kind] = 0.75 * weights[kind] + 0.25 * (5 if improved else 0.5)
    if best is None or score is None:
        return clock.finish(
            req, "INFEASIBLE" if impossible else "UNKNOWN", "No schedule found", trace=trace
        )
    if score[0] == lower and score[1] == 0:
        proven = True
    if verify_search(req, best) != score:
        raise ArithmeticError("Final audit failed")
    return clock.finish(
        req,
        "OPTIMAL" if proven else "FEASIBLE",
        "Global proof" if proven else "Checked incumbent",
        plan=best.model_dump(),
        cost=score[0],
        bound=score[0] if proven else lower,
        initial_score=initial,
        changes=score[1],
        profile=profile,
        trace=trace,
        operator_weights=weights,
    )
