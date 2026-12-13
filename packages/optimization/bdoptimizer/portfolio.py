"""Shared-budget primal and dual portfolio with independent incumbents."""

from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import Field

from .bounds import schedule_bounds
from .core import Contract, Positive, Units
from .industrial import Solution, require
from .lagrangian import ChainProof, decompose, replay_chains
from .large import backlog_bound, dispatch_large
from .quality import QualitySchedule
from .run import Budget
from .scheduling import Schedule, Scheduling, check_schedule
from .selection import RULES, Selector


def base_bound(p):
    b = schedule_bounds(p)[p.objective]
    return max(b, backlog_bound(p)) if p.objective == "weighted_tardiness" else b


def secondary(p, clock, size):
    lower = 0
    details = {}
    if p.objective == "weighted_tardiness" and size <= 100000 and clock.left():
        lower, proof, calls = decompose(p, clock)
        details.update(chain_bound=lower, chain_proof=proof.model_dump(), dual_evaluations=calls)
    plan = None
    if clock.left():
        if size <= 120:
            exact = QualitySchedule.model_construct(
                schema_version="1.4", task="quality_schedule", problem=p, method="exact"
            ).optimize(clock)
            details["secondary_status"] = exact.status
            plan = exact.plan
        else:
            plan = dispatch_large(p, "slack")
    return lower, plan, details


class Portfolio(Contract):
    schema_version: Literal["1.5"]
    task: Literal["portfolio"]
    problem: Scheduling
    workers: Literal[1, 2] = 2
    trials: int = Field(default=5, strict=True, ge=1, le=128)
    window: Units = 120
    max_operations: Positive = 96
    selector: Selector | None = None
    warm_start: Schedule | None = None

    def audit(self, plan):
        check = check_schedule(self.problem, plan)
        require(check.passed, "Invalid schedule")
        return check.objective

    def optimize(self, clock: Budget, *, additional=()):
        p = self.problem
        size = sum(len(j.operations) for j in p.jobs)
        ranking = self.selector.order(p) if self.selector else list(range(len(RULES)))
        priorities = (*additional, *(RULES[i] for i in ranking))
        hybrid = QualitySchedule.model_construct(
            schema_version="1.4",
            task="quality_schedule",
            problem=p,
            warm_start=self.warm_start,
            method="hybrid",
            window=self.window,
            trials=self.trials,
            max_operations=self.max_operations,
        )
        if self.workers == 2:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(secondary, p, clock, size)
                main = hybrid.optimize(clock, priorities=priorities, use_critical=True)
                dual, other, meta = future.result()
        else:
            dual_clock = Budget(
                clock.options.model_copy(
                    update={"time_limit_seconds": clock.options.time_limit_seconds * 0.35}
                ),
                clock.start,
            )
            dual, other, meta = secondary(p, dual_clock, size)
            main = hybrid.optimize(clock, priorities=priorities, use_critical=True)
        # The incumbent price vector may be better on less congested workloads.
        if "proof" in main.details and dual <= (main.bound or 0) and clock.left():
            prior = ChainProof.model_validate(main.details["proof"])
            refined = replay_chains(p, prior)
            if refined > dual:
                dual = refined
                meta.update(
                    chain_bound=dual, chain_proof=prior.model_dump(), price_source="primary"
                )
        lower = max(main.bound or 0, dual)
        extra = check_schedule(p, other) if isinstance(other, Schedule) else None
        alternative = extra.objective if extra and extra.passed else None
        details = {
            **main.details,
            **meta,
            "workers": self.workers,
            "priority_order": ranking,
            "selector": "nearest_neighbors" if self.selector else "default",
            "secondary": "exact" if size <= 120 else "slack",
            "primary_cost": main.cost,
            "secondary_cost": alternative,
            "algorithm": "portfolio",
            "primary_bound": main.bound,
        }
        if meta.get("secondary_status") == "INFEASIBLE":
            require(main.plan is None, "Infeasibility contradicts primary")
            return Solution(
                "INFEASIBLE", details=details, reason="Exact branch proved infeasibility"
            )
        chosen, cost = main.plan, main.cost
        if alternative is not None and (cost is None or alternative < cost):
            chosen, cost = other, alternative
            # The lateness breakdown in main belongs to the primary candidate only.
            for key in ("late_jobs", "total_weighted_lateness", "makespan", "largest_late_costs"):
                details.pop(key, None)
            details["winner"] = "secondary"
        else:
            details["winner"] = "primary"
        if cost is None or chosen is None:
            return Solution(
                "UNKNOWN", bound=lower, details=details, reason="No feasible portfolio incumbent"
            )
        return Solution("OPTIMAL" if lower == cost else "FEASIBLE", chosen, cost, lower, details)
