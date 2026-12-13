"""Adaptive decomposition and independent validation of Planning 1.6."""

from typing import Annotated, Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .advanced import _search
from .certification import Certificate
from .core import Contract, Options
from .decomposed import DecomposedResult
from .delivery import Trips, exact_routes, matrix, route_bound
from .industrial import Solution, digest, require
from .lagrangian import ChainProof, decompose, replay_chains
from .large import dispatch_large
from .logic import benders
from .machine_prices import MachineProof, bottlenecks, machine_dual, replay_machine
from .models_v15 import replay_bound, schedule_value
from .portfolio import Portfolio, base_bound
from .quality import place
from .recombine import RouteSearch
from .run import Budget
from .scheduling import Schedule, Scheduling, build_schedule, check_schedule
from .selection import Selector
from .time_lp import domains, eligible, evaluate, time_lp


class DecomposedSchedule(Contract):
    schema_version: Literal["1.6"]
    task: Literal["decomposed_schedule"]
    problem: Scheduling
    method: Literal["auto", "benders", "adaptive"] = "auto"
    max_iterations: int = Field(default=64, strict=True, ge=1, le=1000)
    workers: Literal[1, 2] = 2
    selector: Selector | None = None
    warm_start: Schedule | None = None

    def use_benders(self):
        return self.method == "benders" or (
            self.method == "auto" and sum(len(j.operations) for j in self.problem.jobs) <= 36
        )

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.method == "benders" and sum(len(j.operations) for j in self.problem.jobs) > 120:
            raise ValueError("Benders supports at most 120 operations")
        if self.selector and self.use_benders():
            raise ValueError("Dispatch selector requires adaptive search")
        return self

    def audit(self, plan):
        return schedule_value(self.problem, plan)

    def optimize(self, clock):
        p = self.problem
        lp = time_lp(p, clock)
        lp_bound = lp["bound"] if lp else 0
        if self.use_benders():
            bound = max(base_bound(p), lp_bound)
            plan = self.warm_start
            cost = self.audit(plan) if plan else None
            first = dispatch_large(p, "due")
            if first:
                check = check_schedule(p, first)
                if check.passed and (cost is None or check.objective < cost):
                    plan, cost = first, check.objective
            plan, cost, bound, cuts, infeasible = benders(
                p, clock, bound, plan, cost, self.max_iterations
            )
            details = {"algorithm": "benders", "cuts": cuts, "master_bound": bound}
            if infeasible:
                return Solution("INFEASIBLE", details=details)
        else:
            # Explore both moderate and strong preferences for shorter weighted jobs.
            extra = () if self.selector else ((1, 0, 35, 30), (1, 0, 85, 60))
            sub = Portfolio.model_construct(
                schema_version="1.5",
                task="portfolio",
                problem=p,
                workers=self.workers,
                trials=5 if self.selector else 7,
                selector=self.selector,
                warm_start=self.warm_start,
            )
            budget = Budget(
                clock.options.model_copy(
                    update={"time_limit_seconds": clock.options.time_limit_seconds * 0.79}
                ),
                clock.start,
            )
            sol = sub.optimize(budget, additional=extra)
            if sol.status == "INFEASIBLE":
                return sol
            plan, cost = sol.plan, sol.cost
            details = {"algorithm": "adaptive", "portfolio": sol.details}
            bound = max(sol.bound or 0, lp_bound)
            if "chain_proof" in sol.details and clock.left():
                proof = ChainProof.model_validate(sol.details["chain_proof"])
                if (
                    cost
                    and (cost - bound) / cost > 0.75
                    and clock.left() > 0.6
                    and len(p.jobs) <= 6000
                ):
                    # Spend half the residual budget resolving coarse buckets
                    # on the weakest certificates. Always retain the old bound.
                    subclock = Budget(
                        clock.options.model_copy(update={"time_limit_seconds": clock.left() * 0.5})
                    )
                    refined, prices, calls = decompose(p, subclock, bins=128, steps=100)
                    if refined > bound:
                        details.update(
                            refined_bound=refined,
                            refined_proof=prices.model_dump(),
                            evaluations=calls,
                        )
                        proof = prices
                        bound = refined
                result = machine_dual(p, proof, clock)
                if result:
                    v, witness = result
                    details.update(machine_bound=v, machine_proof=witness.model_dump())
                    bound = max(bound, v)
                    if cost is not None and cost > bound and clock.left() > 0.05:
                        # Feed machine scarcity into a final primal dispatch. For
                        # larger gaps favor weighted work over release order.
                        rates = dict(zip((m.id for m in p.machines), witness.factors, strict=True))
                        factor = 35 if (cost - bound) / cost > 0.75 else 85
                        keys = [
                            j.release
                            + factor
                            * sum(min(c.duration for c in op.choices) for op in j.operations)
                            / j.weight
                            for j in p.jobs
                        ]
                        order = sorted(range(len(keys)), key=keys.__getitem__)
                        trial = place(p, order, 30 if factor == 35 else 60, 1, rates=rates)
                        if trial:
                            check = check_schedule(p, trial)
                            if check.passed:
                                details["price_guided_cost"] = check.objective
                                if check.objective < cost:
                                    plan, cost = trial, check.objective
        if lp:
            details["time_lp"] = lp
        if plan is None or cost is None:
            return Solution("UNKNOWN", bound=bound, details=details)
        details["bottlenecks"] = bottlenecks(p, plan)
        return Solution("OPTIMAL" if bound == cost else "FEASIBLE", plan, cost, bound, details)


Decomposition = Annotated[DecomposedSchedule | RouteSearch, Field(discriminator="task")]
PLANS = {"route_search": Trips, "decomposed_schedule": Schedule}


def verify_decomposition(req: Decomposition, r: DecomposedResult, seconds: float = 30.0):
    require(req.task == r.task and digest(req) == r.input_sha256, "Input mismatch")
    require(
        r.status in ("OPTIMAL", "FEASIBLE") and r.checked and r.plan is not None,
        "No checked incumbent",
    )
    p = req.problem
    e = r.evidence
    cost = req.audit(PLANS[req.task].model_validate(r.plan))
    bound = r.best_bound
    require(
        bound is not None and 0 <= bound <= cost and cost == r.objective_value, "Invalid objective"
    )
    if bound is None:
        raise ArithmeticError("Missing bound")
    require(
        (bound == cost) == (r.status == "OPTIMAL")
        and e.get("relative_gap") == r.gap
        and e.get("absolute_gap") == cost - bound,
        "Gap inconsistent",
    )
    clock = Budget(Options(time_limit_seconds=seconds))
    optimum = cost if cost == bound else None
    if isinstance(req, RouteSearch):
        d = matrix(req.problem)
        loads = [0, *[s.demand for s in req.problem.stops]]
        if len(loads) <= 12:
            result = exact_routes(d, loads, req.problem.vehicles, req.problem.capacity, clock)
            require(
                result is not None and bound <= result[0] <= cost, "Subset oracle contradiction"
            )
            if result:
                optimum = result[0]
        else:
            require(bound == route_bound(d, loads, req.problem.capacity), "Invalid route bound")
    else:
        base = base_bound(req.problem)
        if "time_lp" in e:
            require(eligible(p), "LP size")
            data = domains(p)
            require(data is not None, "Empty LP")
            v = evaluate(data, e["time_lp"].get("prices", []))
            require(v == e["time_lp"].get("bound"), "LP bound mismatch")
            base = max(base, v)
        if req.use_benders():
            require(bound == e.get("master_bound") and bound >= base, "Invalid master bound")
            if bound > base:
                # A separate monolithic solve must rule out every better schedule.
                b = build_schedule(req.problem)
                b.model.add(b.metrics[req.problem.objective] < bound)
                _, status = _search(b.model, clock.options, clock.deadline)
                require(status == cp.INFEASIBLE, "Benders proof contradicted or timed out")
        else:
            original = Portfolio.model_construct(
                schema_version="1.5", task="portfolio", problem=req.problem
            )
            base = max(base, replay_bound(original, e.get("portfolio", {})))
            if "refined_proof" in e or "refined_bound" in e:
                refined = replay_chains(p, ChainProof.model_validate(e.get("refined_proof")))
                require(refined == e.get("refined_bound"), "Refined bound mismatch")
                base = max(base, refined)
            if "machine_proof" in e or "machine_bound" in e:
                amount = replay_machine(p, MachineProof.model_validate(e.get("machine_proof")))
                require(amount == e.get("machine_bound"), "Machine bound mismatch")
                base = max(base, amount)
            require(bound == base, "Adaptive bound mismatch")
    return Certificate(
        task=r.task,
        input_sha256=r.input_sha256,
        objective=cost,
        exact_minimum=optimum,
        states=0,
        optimality="unverified"
        if optimum is None
        else "verified"
        if optimum == cost
        else "suboptimal",
    )
