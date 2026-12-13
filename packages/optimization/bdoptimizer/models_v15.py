"""Planning 1.5. Independently replay incumbents and require reproducible bounds."""

from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field

from .certification import Certificate, Counter, Exhausted, timetables
from .columns import ColumnDelivery, RouteProof, distances, replay_routes
from .core import Contract, Status
from .delivery import Trips, route_bound
from .dual import PriceProof, verify_prices
from .industrial import digest, require
from .lagrangian import ChainProof, replay_chains
from .large import LargeSchedule
from .models_v14 import permutations_oracle
from .portfolio import Portfolio, base_bound
from .scheduling import Schedule

Convergence = Annotated[Portfolio | ColumnDelivery, Field(discriminator="task")]
PLANS = {"portfolio": Schedule, "column_delivery": Trips}


class ConvergenceResult(Contract):
    schema_version: Literal["1.5"] = "1.5"
    task: Literal["portfolio", "column_delivery"]
    status: Status
    reason: str
    elapsed_seconds: float
    time_limit_seconds: float
    seed: int
    input_sha256: str
    objective_value: int | None = None
    best_bound: int | None = None
    plan: dict[str, Any] | None = None
    checked: bool = False
    evidence: dict[str, Any] = Field(default_factory=dict)

    @property
    def gap(self):
        if self.objective_value is None or self.best_bound is None:
            return None
        return (self.objective_value - self.best_bound) / max(1, self.objective_value)


def schedule_value(p, plan):
    """Chronological replay without calling the scheduling model or its checker."""
    operations = {op.id: (j, i, op) for j in p.jobs for i, op in enumerate(j.operations)}
    fixed = {a.operation: a for a in p.frozen}
    resources = {m.id: 0 for m in p.machines}
    blocked = {m.id: m.outages for m in p.machines}
    next_job = {j.id: (0, j.release) for j in p.jobs}
    late = finish = 0
    for a in sorted(plan.assignments, key=lambda a: a.start):
        require(a.operation in operations, "Unknown or repeated operation")
        j, i, op = operations.pop(a.operation)
        k, t = next_job[j.id]
        require(k == i and t <= a.start < a.end <= p.horizon, "Invalid precedence or time")
        require(
            any(c.machine == a.machine and c.duration == a.end - a.start for c in op.choices),
            "Invalid resource assignment",
        )
        require(fixed.get(op.id, a) == a, "Changed commitment")
        require(
            resources[a.machine] <= a.start
            and all(a.end <= o.start or o.end <= a.start for o in blocked[a.machine]),
            "Capacity conflict",
        )
        resources[a.machine] = a.end
        next_job[j.id] = (k + 1, a.end)
        finish = max(finish, a.end)
        if i + 1 == len(j.operations):
            arrival = a.end - j.return_minutes
            require(j.deadline is None or arrival <= j.deadline, "Late delivery")
            late += j.weight * max(0, arrival - j.due)
    require(not operations, "Missing operation")
    return finish if p.objective == "makespan" else late


def replay_bound(request, e):
    p = request.problem
    if isinstance(request, Portfolio):
        base = base_bound(request.problem)
        if "proof" in e or "price_bound" in e:
            amount = verify_prices(p, PriceProof.model_validate(e.get("proof")))
            require(amount == e.get("price_bound"), "Incorrect price proof")
            base = max(base, amount)
        require(base == e.get("primary_bound"), "Incorrect primary bound")
        if "chain_proof" in e or "chain_bound" in e:
            amount = replay_chains(p, ChainProof.model_validate(e.get("chain_proof")))
            require(amount == e.get("chain_bound"), "Incorrect chain proof")
            base = max(base, amount)
    else:
        base = route_bound(np.asarray(distances(p)), [0, *[s.demand for s in p.stops]], p.capacity)
        require(base == e.get("distance_bound"), "Incorrect distance bound")
        if "route_proof" in e or "route_bound" in e:
            amount = replay_routes(p, RouteProof.model_validate(e.get("route_proof")))
            require(amount == e.get("route_bound"), "Incorrect route proof")
            base = max(base, amount)
    return base


def verify_convergence(request: Convergence, r: ConvergenceResult, limit: int = 100000):
    if limit < 0:
        raise ValueError("Negative state limit")
    require(r.task == request.task and r.input_sha256 == digest(request), "Request mismatch")
    require(
        r.checked and r.plan is not None and r.status in ("OPTIMAL", "FEASIBLE"),
        "Missing incumbent",
    )
    if isinstance(request, Portfolio):
        value = schedule_value(request.problem, Schedule.model_validate(r.plan))
    else:
        value = request.problem.audit(Trips.model_validate(r.plan))
    b = replay_bound(request, r.evidence)
    require(
        value == r.objective_value and b == r.best_bound and b <= value,
        "Invalid objective or bound",
    )
    require((r.status == "OPTIMAL") == (b == value), "Invalid status")
    require(
        r.evidence.get("absolute_gap") == value - b and r.evidence.get("relative_gap") == r.gap,
        "Invalid gap",
    )
    counter = Counter(limit)
    optimum = value if b == value else None
    if limit:
        try:
            costs = (
                timetables(
                    LargeSchedule.model_construct(
                        schema_version="1.3", task="large_schedule", problem=request.problem
                    ),
                    counter,
                )
                if isinstance(request, Portfolio)
                else permutations_oracle(request.problem, counter)
            )
            oracle = min(costs, default=None)
            require(oracle is not None and b <= oracle <= value, "Enumeration contradiction")
            optimum = oracle
        except Exhausted:
            pass
    return Certificate(
        task=r.task,
        input_sha256=r.input_sha256,
        objective=value,
        exact_minimum=optimum,
        states=counter.states,
        optimality="unverified"
        if optimum is None
        else "verified"
        if optimum == value
        else "suboptimal",
    )
