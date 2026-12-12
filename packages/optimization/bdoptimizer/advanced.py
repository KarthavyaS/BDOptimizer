"""Strict priorities, epsilon-constraint Pareto search and bounded repair proposals."""

from hashlib import sha256
from time import perf_counter
from typing import Literal

from ortools.sat.python import cp_model as cp

from .advanced_models import Built, Decision, build_problem, measure
from .allocation import Allocation
from .bounds import schedule_bounds
from .compiler import compile_allocation
from .core import Contract, Options, Status, integral
from .diagnostics import precheck
from .inventory import Inventory, compile_inventory
from .policy import OBJECTIVES, PlanningSpec
from .resources import Setup
from .routing import Routing
from .scheduling import Scheduling
from .solvers import version


class Tier(Contract):
    objective: str
    status: Status
    value: int | None = None
    lower_bound: float | None = None


class Candidate(Contract):
    plan: Decision
    metrics: dict[str, int]
    setups: tuple[Setup, ...]
    tiers: tuple[Tier, ...]
    increases: dict[str, int]
    checked: Literal[True] = True


class Conflict(Contract):
    rule_ids: tuple[str, ...]
    irreducible: bool
    base_infeasible: bool
    base_rows: tuple[str, ...] = ()
    details: tuple[str, ...] = ()


class Analysis(Contract):
    schema_version: Literal["1.1"] = "1.1"
    problem_type: Literal["allocation", "inventory", "scheduling", "routing"]
    currency: str | None
    status: Status
    reason: str
    solver: str
    options: Options
    input_sha256: str
    elapsed_seconds: float
    mode: Literal["lexicographic", "pareto"]
    objectives: tuple[str, ...]
    units: dict[str, str]
    lower_bounds: dict[str, int]
    complete: bool
    solutions: tuple[Candidate, ...] = ()
    conflict: Conflict | None = None
    repair: Candidate | None = None
    repair_status: Status | None = None


def _search(m: cp.CpModel, options: Options, deadline: float):
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = options.seed
    left = deadline - perf_counter()
    if left <= 0:
        return solver, cp.UNKNOWN
    solver.parameters.max_time_in_seconds = left
    status = solver.solve(m)
    if status == cp.MODEL_INVALID:
        raise RuntimeError(solver.solution_info())
    return solver, status


def lex(
    spec: PlanningSpec,
    b: Built,
    options: Options,
    deadline: float,
    *,
    repair: bool = False,
    cap: int | None = None,
) -> tuple[Status, Candidate | None]:
    # Clone before adding priority equalities so a frontier point never locks its successor.
    model = b.model.clone()
    goals = ("relaxation_cost",) if repair else spec.objectives
    if cap is not None:
        model.add(b.metrics[spec.objectives[1]] <= cap)
    tiers: list[Tier] = []
    candidate = None
    for name in goals:
        expr = b.metrics[name]
        model.minimize(expr)
        solver, status = _search(model, options, deadline)
        if status == cp.INFEASIBLE:
            if candidate:
                raise ValueError("A proven priority lock excluded its own incumbent")
            return "INFEASIBLE", None
        if status == cp.UNKNOWN:
            if candidate is None:
                return "UNKNOWN", None
            tiers.append(Tier(objective=name, status="UNKNOWN"))
            return "FEASIBLE", candidate.model_copy(update={"tiers": tuple(tiers)})
        proven = status == cp.OPTIMAL
        raw = tuple(solver.value(x) for x in b.decisions)
        plan = b.decode(raw)
        metrics, setups, increases = measure(spec, plan, repair)
        for key, expression in b.metrics.items():
            if solver.value(expression) != metrics[key]:
                raise ValueError(f"Independent metric mismatch for {key}")
        if any(solver.value(x) != increases.get(k, 0) for k, x in b.violations.items()):
            raise ValueError("Inconsistent relaxation increments")
        if cap is not None and metrics[spec.objectives[1]] > cap:
            raise ValueError("Pareto cutoff violated")
        if any(metrics[t.objective] != t.value for t in tiers):
            raise ValueError("Higher priority changed")
        value = metrics[name]
        bound = solver.best_objective_bound
        if (
            value != integral(solver.objective_value)
            or bound > value + 1e-6
            or (proven and abs(bound - value) > 1e-6)
        ):
            raise ValueError("Invalid objective evidence")
        tiers.append(
            Tier(
                objective=name,
                status="OPTIMAL" if proven else "FEASIBLE",
                value=value,
                lower_bound=bound,
            )
        )
        candidate = Candidate(
            plan=plan,
            metrics=metrics,
            setups=tuple(setups),
            tiers=tuple(tiers),
            increases=increases,
        )
        if not proven:
            return "FEASIBLE", candidate
        model.add(expr == value)
    return "OPTIMAL", candidate


def base_evidence(spec: PlanningSpec, options: Options, deadline: float) -> Conflict:
    """Explain a base conflict without ever changing its mandatory constraints."""
    p = spec.problem
    details = []
    rows = []
    if isinstance(p, (Allocation, Inventory)):
        if isinstance(p, Allocation):
            details.extend(precheck(p))
        if perf_counter() < deadline:
            base = compile_allocation(p) if isinstance(p, Allocation) else compile_inventory(p)
            m = cp.CpModel()
            x = [m.new_int_var(0, c.upper, f"x{i}") for i, c in enumerate(base.columns)]
            names = {}
            for row in base.rows:
                expr = sum(k * x[i] for i, k in row.terms)
                flag = m.new_bool_var(row.label)
                m.add(expr == row.limit if row.equality else expr <= row.limit).only_enforce_if(
                    flag
                )
                m.add_assumption(flag)
                names[flag.index] = row.label
            solver, status = _search(m, options, deadline)
            if status == cp.INFEASIBLE:
                rows = [names[i] for i in solver.sufficient_assumptions_for_infeasibility()]
    elif isinstance(p, Scheduling):
        bound = schedule_bounds(p)["makespan"]
        if bound > p.horizon:
            details.append(f"At least {bound} minutes needed within horizon {p.horizon}")
        for j in p.jobs:
            ready = (
                j.release
                + sum(min(c.duration for c in op.choices) for op in j.operations)
                - j.return_minutes
            )
            if j.deadline is not None and ready > j.deadline:
                details.append(f"{j.id} cannot be delivered before {ready}, deadline {j.deadline}")
    elif isinstance(p, Routing):
        shortage = sum(s.units for s in p.stops) - sum(v.capacity for v in p.vehicles)
        if shortage > 0:
            details.append(f"Fleet capacity shortfall of {shortage} units")
        largest = max(v.capacity for v in p.vehicles)
        details.extend(
            f"{s.id} exceeds every vehicle capacity" for s in p.stops if s.units > largest
        )
    return Conflict(
        rule_ids=(),
        irreducible=True,
        base_infeasible=True,
        base_rows=tuple(rows),
        details=tuple(details),
    )


def diagnose(spec: PlanningSpec, options: Options, deadline: float) -> Conflict:
    # Deletion filter relative to immutable base model. A timed-out deletion
    # cannot prove that a rule is necessary, so retain it in the sufficient set.
    keep = list(spec.constraints)
    exact = True
    for rule in spec.constraints:
        if perf_counter() >= deadline:
            exact = False
            break
        subset = tuple(x for x in keep if x.id != rule.id)
        trial = spec.model_copy(update={"constraints": subset, "propose_relaxation": False})
        model = build_problem(trial).model
        _, status = _search(model, options, deadline)
        if status == cp.INFEASIBLE:
            keep.remove(rule)
        elif status == cp.UNKNOWN:
            exact = False
    if not keep:
        return base_evidence(spec, options, deadline)
    return Conflict(rule_ids=tuple(r.id for r in keep), irreducible=exact, base_infeasible=False)


def analyze(spec: PlanningSpec, options: Options) -> Analysis:
    start = perf_counter()
    deadline = start + options.time_limit_seconds
    bounds = schedule_bounds(spec.problem) if isinstance(spec.problem, Scheduling) else {}

    def finish(
        status: Status,
        reason: str,
        solutions: tuple[Candidate, ...] = (),
        *,
        complete: bool = False,
        conflict: Conflict | None = None,
        repair: Candidate | None = None,
        repair_status: Status | None = None,
    ) -> Analysis:
        return Analysis(
            problem_type=spec.problem.problem_type,
            currency=spec.problem.currency
            if isinstance(spec.problem, (Allocation, Inventory))
            else None,
            status=status,
            reason=reason,
            options=options,
            solver=version(options),
            elapsed_seconds=perf_counter() - start,
            input_sha256=sha256(spec.model_dump_json().encode()).hexdigest(),
            objectives=spec.objectives,
            mode=spec.mode,
            lower_bounds=bounds,
            complete=complete,
            units=dict(OBJECTIVES[spec.problem.problem_type])
            | ({"relaxation_cost": "penalty units"} if repair is not None else {}),
            solutions=solutions,
            conflict=conflict,
            repair=repair,
            repair_status=repair_status,
        )

    try:
        b = build_problem(spec)
        points: list[Candidate] = []
        cap = None
        while True:
            status, candidate = lex(spec, b, options, deadline, cap=cap)
            if status == "INFEASIBLE":
                if points:
                    return finish("OPTIMAL", "Frontier exhausted", tuple(points), complete=True)
                repair = None
                repair_status = None
                if spec.propose_relaxation:
                    repair_status, repair = lex(
                        spec, build_problem(spec, repair=True), options, deadline, repair=True
                    )
                    if repair and not repair.increases:
                        raise ValueError("Zero-cost repair contradicts infeasibility")
                conflict = diagnose(spec, options, deadline)
                reason = (
                    "Base constraints infeasible"
                    if conflict.base_infeasible
                    else "Conflicting rules relative to the base model"
                )
                return finish(
                    "INFEASIBLE",
                    reason,
                    complete=True,
                    conflict=conflict,
                    repair=repair,
                    repair_status=repair_status,
                )
            if spec.mode == "lexicographic":
                return finish(
                    status,
                    "Priorities proven" if status == "OPTIMAL" else "Search budget exhausted",
                    (candidate,) if candidate else (),
                    complete=status == "OPTIMAL",
                )
            if status != "OPTIMAL" or candidate is None:
                # Never label an unproven candidate nondominated.
                return finish(
                    "FEASIBLE" if points else "UNKNOWN",
                    "Frontier search interrupted",
                    tuple(points),
                )
            points.append(candidate)
            second = candidate.metrics[spec.objectives[1]]
            if second == 0:
                return finish(
                    "OPTIMAL", "Second objective reached zero", tuple(points), complete=True
                )
            if spec.max_points is not None and len(points) >= spec.max_points:
                return finish("FEASIBLE", "Point limit reached", tuple(points))
            cap = second - 1
    except (ValueError, ArithmeticError) as exc:
        return finish("VALIDATION_FAILED", str(exc))
    except (RuntimeError, OverflowError) as exc:
        return finish("SOLVER_ERROR", str(exc))
