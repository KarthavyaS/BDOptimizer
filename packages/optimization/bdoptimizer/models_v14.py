"""Planning 1.4 request and independent replay boundary."""

from itertools import combinations, permutations
from typing import Annotated, Any, Literal

from pydantic import Field

from .bounds import schedule_bounds
from .certification import Certificate, Counter, Exhausted, timetables
from .core import Contract, Status
from .delivery import Delivery, Trips, matrix, route_bound
from .dual import PriceProof, verify_prices
from .industrial import digest, require
from .large import LargeSchedule, backlog_bound
from .quality import QualitySchedule
from .scheduling import Schedule
from .uncertain import StochasticStock, StockPolicy

Quality = Annotated[QualitySchedule | Delivery | StochasticStock, Field(discriminator="task")]
PLANS = {"quality_schedule": Schedule, "delivery": Trips, "stochastic_stock": StockPolicy}


class QualityResult(Contract):
    schema_version: Literal["1.4"] = "1.4"
    task: Literal["quality_schedule", "delivery", "stochastic_stock"]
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


def permutations_oracle(p: Delivery, counter: Counter):
    n = len(p.stops)
    if n > 8:
        raise Exhausted
    for order in permutations(s.id for s in p.stops):
        for count in range(1, min(n, p.vehicles) + 1):
            for cuts in combinations(range(1, n), count - 1):
                counter.step()
                routes = tuple(order[a:b] for a, b in zip((0, *cuts), (*cuts, n), strict=True))
                try:
                    yield p.audit(Trips(routes=routes))
                except ArithmeticError:
                    continue


def verify_quality(p: Quality, r: QualityResult, limit: int = 100000):
    if limit < 0:
        raise ValueError("Negative enumeration limit")
    require(p.task == r.task and digest(p) == r.input_sha256, "Input mismatch")
    require(
        r.checked and r.plan is not None and r.status in ("FEASIBLE", "OPTIMAL"), "No incumbent"
    )
    value = p.audit(PLANS[p.task].model_validate(r.plan))
    require(
        value == r.objective_value and r.best_bound is not None and 0 <= r.best_bound <= value,
        "Invalid cost or bound",
    )
    require(
        r.evidence.get("relative_gap") == r.gap
        and r.best_bound is not None
        and r.evidence.get("absolute_gap") == value - r.best_bound,
        "Inconsistent reported gap",
    )
    if r.status == "OPTIMAL":
        require(r.best_bound == value, "Open proof gap")
    if isinstance(p, StochasticStock):
        require(r.evidence.get("denominator") == p.denominator(), "Incorrect cost scale")
    replay = 0
    if isinstance(p, QualitySchedule) and "proof" in r.evidence:
        replay = verify_prices(p.problem, PriceProof.model_validate(r.evidence["proof"]))
        require(
            replay == r.evidence.get("price_bound") and replay <= value,
            "Price certificate mismatch",
        )
    if isinstance(p, QualitySchedule):
        hybrid = p.method == "hybrid" or (
            p.method == "auto" and sum(len(j.operations) for j in p.problem.jobs) > 120
        )
        if hybrid:
            base = schedule_bounds(p.problem)[p.problem.objective]
            if p.problem.objective == "weighted_tardiness":
                base = max(base, backlog_bound(p.problem))
            require(r.best_bound == max(base, replay), "Hybrid bound cannot be reproduced")
    if isinstance(p, Delivery) and (p.method in ("sweep", "guided") or len(p.stops) > 11):
        bound = route_bound(matrix(p), [0, *[d.demand for d in p.stops]], p.capacity)
        require(r.best_bound == bound, "Unreproducible route bound")
    counter = Counter(limit)
    optimum = 0 if value == 0 else None
    if limit and value and not isinstance(p, StochasticStock):
        try:
            costs = (
                permutations_oracle(p, counter)
                if isinstance(p, Delivery)
                else timetables(
                    LargeSchedule(schema_version="1.3", task="large_schedule", problem=p.problem),
                    counter,
                )
            )
            optimum = min(costs, default=None)
            require(
                optimum is not None
                and r.best_bound is not None
                and r.best_bound <= optimum <= value,
                "Oracle contradiction",
            )
        except Exhausted:
            pass
    return Certificate(
        task=p.task,
        input_sha256=r.input_sha256,
        objective=value,
        optimality="unverified"
        if optimum is None
        else "verified"
        if optimum == value
        else "suboptimal",
        exact_minimum=optimum,
        states=counter.states,
    )
