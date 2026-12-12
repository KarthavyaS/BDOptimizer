"""Native adapters. Never read decision values unless a primal solution exists."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite

import highspy as hs
import ortools
from ortools.sat.python import cp_model as cp

from .compiler import Model
from .core import Options, Status, integral


@dataclass(frozen=True)
class Outcome:
    status: Status
    reason: str
    values: tuple[int, ...] = ()
    objective: int | None = None
    bound: float | None = None


def version(options: Options) -> str:
    if options.solver == "highs":
        return "HiGHS " + hs.Highs().version()
    return "CP-SAT " + ortools.__version__


def solve_highs(model: Model, options: Options) -> Outcome:
    h = hs.Highs()
    h.silent()
    for name, value in {
        "threads": 1,
        "random_seed": options.seed,
        "time_limit": options.time_limit_seconds,
        "mip_abs_gap": 0.0,
        "mip_rel_gap": 0.0,
    }.items():
        if h.setOptionValue(name, value) != hs.HighsStatus.kOk:
            raise RuntimeError(f"HiGHS rejected option {name}")
    variables = [h.addIntegral(ub=c.upper, obj=c.cost) for c in model.columns]
    for row in model.rows:
        if not row.terms:
            continue
        expr = h.qsum(k * variables[i] for i, k in row.terms)
        h.addConstr(expr == row.limit if row.equality else expr <= row.limit)
    if h.run() == hs.HighsStatus.kError:
        return Outcome("SOLVER_ERROR", "HiGHS execution failed")
    status = h.getModelStatus()
    reason = h.modelStatusToString(status)
    codes = hs.HighsModelStatus
    if status == codes.kInfeasible:
        return Outcome("INFEASIBLE", reason)
    if status not in (
        codes.kOptimal,
        codes.kTimeLimit,
        codes.kIterationLimit,
        codes.kSolutionLimit,
        codes.kInterrupt,
    ):
        return Outcome("SOLVER_ERROR", reason)
    info = h.getInfo()
    solution = h.getSolution()
    if not solution.value_valid or info.primal_solution_status != hs.kSolutionStatusFeasible:
        return Outcome("UNKNOWN", reason)
    bound = info.mip_dual_bound
    return Outcome(
        "OPTIMAL" if status == codes.kOptimal else "FEASIBLE",
        reason,
        tuple(integral(v) for v in solution.col_value),
        integral(h.getObjectiveValue()),
        bound if isfinite(bound) else None,
    )


def run_cp(m: cp.CpModel, variables: Sequence[cp.IntVar], options: Options) -> Outcome:
    solver = cp.CpSolver()
    solver.parameters.max_time_in_seconds = options.time_limit_seconds
    solver.parameters.random_seed = options.seed
    solver.parameters.num_search_workers = 1
    status = solver.solve(m)
    if status == cp.INFEASIBLE:
        return Outcome("INFEASIBLE", "CP-SAT proved infeasibility")
    if status == cp.MODEL_INVALID:
        return Outcome("SOLVER_ERROR", solver.solution_info())
    if status not in (cp.OPTIMAL, cp.FEASIBLE):
        return Outcome("UNKNOWN", "Search stopped without a feasible plan")
    return Outcome(
        "OPTIMAL" if status == cp.OPTIMAL else "FEASIBLE",
        solver.status_name(status),
        tuple(solver.value(x) for x in variables),
        integral(solver.objective_value),
        solver.best_objective_bound,
    )


def solve_cp(model: Model, options: Options) -> Outcome:
    m = cp.CpModel()
    x = [m.new_int_var(0, c.upper, f"x{i}") for i, c in enumerate(model.columns)]
    for row in model.rows:
        expr = sum(k * x[i] for i, k in row.terms)
        m.add(expr == row.limit if row.equality else expr <= row.limit).with_name(row.label)
    m.minimize(sum(c.cost * x[i] for i, c in enumerate(model.columns)))
    return run_cp(m, x, options)


ADAPTERS = {"highs": solve_highs, "cp_sat": solve_cp}


def solve_model(model: Model, options: Options) -> Outcome:
    for row in model.rows:
        if not row.terms and row.equality and row.limit:
            return Outcome("INFEASIBLE", f"No eligible decision for {row.label}")
    if not model.columns:
        return Outcome("OPTIMAL", "Empty feasible allocation", (), 0, 0)
    return ADAPTERS[options.solver](model, options)
