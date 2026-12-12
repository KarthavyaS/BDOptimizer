"""Planning 1.2 entry points, dominance cuts and controlled scenario comparisons."""

from typing import Annotated, Any, Literal, Self

from pydantic import Field, TypeAdapter, model_validator

from .advanced import lex
from .advanced_models import build_problem
from .core import MAX_TOTAL, Contract, Id, Positive, Units, unique
from .facility import Facility, solve_facility
from .network import Network, solve_network
from .policy import BaseProblem, PlanningSpec
from .routing import Depot, Routing, build_routes, check_routes, decode_routes
from .run import Budget, Request
from .search import Search, solve_search
from .solvers import run_cp


class Fleet(Request):
    task: Literal["fleet"]
    problem: Routing
    depots: tuple[Depot, ...] = ()
    pairs: tuple[tuple[Id, Id], ...] = ()

    @model_validator(mode="after")
    def valid(self) -> Self:
        unique([d.vehicle for d in self.depots], "custom depot vehicle")
        stops = {s.id for s in self.problem.stops}
        for d in self.depots:
            if (
                d.vehicle not in {v.id for v in self.problem.vehicles}
                or len(d.inbound) != len(stops)
                or len(d.outbound) != len(stops)
                or set(d.eligible or ()) - stops
            ):
                raise ValueError("Check depot legs, vehicle and eligible stops")
        if any(a == b or {a, b} - stops for a, b in self.pairs):
            raise ValueError("Invalid precedence")
        if (
            sum(sum(d.inbound) + sum(d.outbound) + d.activation_minutes for d in self.depots)
            + len(self.problem.vehicles) * sum(map(sum, self.problem.travel_minutes))
            > MAX_TOTAL
        ):
            raise ValueError("Unsafe fleet objective")
        return self


def fleet(p: Fleet, b: Budget):
    m, x, metrics = build_routes(p.problem, p.depots, p.pairs)
    m.minimize(metrics["travel_minutes"])
    if not b.left():
        return b.finish(p, "UNKNOWN", "Budget exhausted")
    r = run_cp(m, x, b.options.model_copy(update={"time_limit_seconds": b.left()}))
    if not r.values:
        return b.finish(p, r.status, r.reason)
    routes = decode_routes(p.problem, r.values, p.depots)
    check = check_routes(p.problem, routes, r.objective, p.depots, p.pairs)
    if check.errors:
        raise ArithmeticError(str(check.errors))
    return b.finish(
        p, r.status, r.reason, plan=routes.model_dump(), cost=check.objective, bound=r.bound
    )


class Frontier(Request):
    task: Literal["frontier"]
    policy: PlanningSpec
    max_points: Positive = 100

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.policy.propose_relaxation:
            raise ValueError("Run repairs separately with planning 1.1")
        if self.policy.mode != "lexicographic" or len(self.policy.objectives) < 2:
            raise ValueError("Provide at least two objectives in priority order")
        return self


def frontier(p: Frontier, b: Budget):
    spec = p.policy
    model = build_problem(spec)
    points = []
    exhausted = False
    while len(points) < p.max_points and b.left():
        status, solution = lex(spec, model, b.options, b.deadline)
        if status == "INFEASIBLE":
            exhausted = True
            break
        if status != "OPTIMAL" or solution is None:
            break
        points.append(solution.model_dump(mode="json"))
        # Any remaining vector must improve at least one dimension of EACH known point.
        better = []
        for key in spec.objectives:
            flag = model.model.new_bool_var("improve")
            model.model.add(model.metrics[key] < solution.metrics[key]).only_enforce_if(flag)
            better.append(flag)
        model.model.add_bool_or(better)
    return b.finish(
        p,
        ("OPTIMAL" if exhausted else "FEASIBLE")
        if points
        else ("INFEASIBLE" if exhausted else "UNKNOWN"),
        "Exhausted" if exhausted else "Point or time limit",
        plan={"points": points} if points else None,
        complete=exhausted,
        objectives=spec.objectives,
    )


class Change(Contract):
    name: Id
    path: tuple[Id | Units, ...] = Field(min_length=1)
    value: Units


class Sensitivity(Request):
    task: Literal["sensitivity"]
    problem: BaseProblem
    changes: tuple[Change, ...] = Field(min_length=1)

    def scenario(self, c: Change) -> BaseProblem:
        obj = self.problem.model_dump(mode="json")
        node: Any = obj
        try:
            for part in c.path[:-1]:
                node = node[part]
            key = c.path[-1]
            if type(node[key]) is not int:
                raise ValueError("Change an existing integer only")
            node[key] = c.value
        except (IndexError, KeyError, TypeError) as exc:
            raise ValueError("Invalid parameter path") from exc
        return TypeAdapter(BaseProblem).validate_python(obj)

    @model_validator(mode="after")
    def valid(self) -> Self:
        unique(["base", *(c.name for c in self.changes)], "scenario")
        for c in self.changes:
            self.scenario(c)
        return self


def sensitivity(p: Sensitivity, b: Budget):
    from .engine import OptimizationEngine

    engine = OptimizationEngine()
    rows = []
    for i, c in enumerate([None, *p.changes]):
        instance = p.problem if c is None else p.scenario(c)
        seconds = b.left() / (len(p.changes) + 1 - i)
        if seconds <= 0:
            break
        r = engine.solve(instance, seed=b.options.seed, time_limit_seconds=seconds)
        if r.status in ("SOLVER_ERROR", "VALIDATION_FAILED"):
            return b.finish(p, r.status, r.reason, scenarios=rows)
        value = getattr(r, "objective_value", None)
        delta = (
            value - rows[0]["value"]
            if i and rows[0]["status"] == "OPTIMAL" and r.status == "OPTIMAL"
            else None
        )
        rows.append(
            {"name": c.name if c else "base", "status": r.status, "value": value, "delta": delta}
        )
    complete = len(rows) == len(p.changes) + 1 and all(
        r["status"] in ("OPTIMAL", "INFEASIBLE") for r in rows
    )
    if not rows or rows[0]["status"] not in ("OPTIMAL", "FEASIBLE"):
        return b.finish(
            p,
            "INFEASIBLE" if rows and rows[0]["status"] == "INFEASIBLE" else "UNKNOWN",
            "No feasible baseline",
            scenarios=rows,
            complete=complete,
        )
    return b.finish(
        p,
        "OPTIMAL" if complete else "FEASIBLE",
        "Independent scenario comparison",
        plan={"scenarios": rows},
        complete=complete,
    )


Experiment = Annotated[
    Search | Facility | Network | Fleet | Sensitivity | Frontier, Field(discriminator="task")
]


def run_experiment(p: Experiment, b: Budget):
    try:
        if isinstance(p, Search):
            return solve_search(p, b)
        if isinstance(p, Facility):
            return solve_facility(p, b)
        if isinstance(p, Network):
            return solve_network(p, b)
        if isinstance(p, Fleet):
            return fleet(p, b)
        if isinstance(p, Frontier):
            return frontier(p, b)
        return sensitivity(p, b)
    except ArithmeticError as exc:
        return b.finish(p, "VALIDATION_FAILED", str(exc))
    except (RuntimeError, OverflowError) as exc:
        return b.finish(p, "SOLVER_ERROR", str(exc))
