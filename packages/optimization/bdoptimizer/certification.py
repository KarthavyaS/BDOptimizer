"""Solver-independent small-instance oracles and persisted result replay."""

from itertools import pairwise, product
from math import prod
from typing import Literal

from .core import Contract
from .industrial import IndustrialResult, digest, require
from .large import LargeSchedule
from .models_v13 import PLANS, Industrial
from .pickup import PickupDelivery
from .recourse import Recourse
from .roster import Roster, RosterPlan, Shift
from .scheduling import Assignment, Schedule
from .stock import StockNetwork


class Certificate(Contract):
    task: str
    input_sha256: str
    objective: int
    feasibility: Literal["verified"] = "verified"
    optimality: Literal["verified", "suboptimal", "unverified"]
    exact_minimum: int | None
    states: int


class Exhausted(Exception):
    pass


class Counter:
    def __init__(self, limit):
        self.limit = limit
        self.states = 0

    def step(self):
        if self.states >= self.limit:
            raise Exhausted
        self.states += 1

    def combinations(self, limits):
        if len(limits) > 500 or prod(limits) > self.limit:
            raise Exhausted
        for row in product(*(range(k) for k in limits)):
            self.step()
            yield row


def purchases(p: Recourse, c: Counter):
    for quantities in c.combinations([i.limit + 1 for i in p.items]):
        cost = sum(i.price * q for i, q in zip(p.items, quantities, strict=True))
        if cost > p.budget:
            continue
        outcomes = []
        for s in p.scenarios:
            payment = cost
            for i, q in zip(p.items, quantities, strict=True):
                d = s.demand[i.id]
                payment += max(d - q, 0) * i.rush + max(q - d, 0) * i.excess
            outcomes.append(payment)
        yield (
            max(outcomes)
            if p.criterion == "worst_case"
            else sum(s.weight * v for s, v in zip(p.scenarios, outcomes, strict=True))
        )


def timetables(p: LargeSchedule, c: Counter):
    problem = p.problem
    if sum(len(j.operations) for j in problem.jobs) > 30:
        raise Exhausted
    locks = {a.operation: a for a in problem.frozen}
    options = []
    for job in problem.jobs:
        for op in job.operations:
            if op.id in locks:
                options.append([locks[op.id]])
                continue
            if sum(
                max(0, problem.horizon - job.release - x.duration + 1) for x in op.choices
            ) > min(c.limit, 10000):
                raise Exhausted
            options.append(
                [
                    Assignment(operation=op.id, machine=x.machine, start=t, end=t + x.duration)
                    for x in op.choices
                    for t in range(job.release, problem.horizon - x.duration + 1)
                ]
            )
    for row in c.combinations([len(x) for x in options]):
        try:
            yield p.audit(
                Schedule.model_construct(
                    assignments=tuple(o[k] for o, k in zip(options, row, strict=True))
                )
            )
        except ArithmeticError:
            continue


def rosters(p: Roster, c: Counter):
    # Exhaust each employee's permissible shift subsets before combining rosters.
    workers = []
    for w in p.people:
        choices = []
        # Derive options from calendar days independently of CP model generation.
        for day in range(p.days):
            for template in p.templates:
                if template.days is not None and day not in template.days:
                    continue
                for minute, skill, offset in product(
                    template.starts, w.skills, template.break_offsets or [None]
                ):
                    start = 1440 * day + minute
                    end = start + template.duration
                    if any(
                        window.start <= start and end <= window.end for window in w.availability
                    ):
                        choices.append(
                            Shift(
                                person=w.id,
                                template=template.id,
                                skill=skill,
                                start=start,
                                end=end,
                                break_start=None if offset is None else start + offset,
                            )
                        )
                        if len(choices) > 24:
                            raise Exhausted
        feasible = []
        for (mask,) in c.combinations([1 << len(choices)]):
            shifts = sorted(
                (s for j, s in enumerate(choices) if mask >> j & 1), key=lambda s: s.start
            )
            if any(b.start < a.end + p.policy.rest for a, b in pairwise(shifts)):
                continue
            if any(
                sum(s.start // 1440 == day for s in shifts) > p.policy.shifts_per_day
                for day in {s.start // 1440 for s in shifts}
            ):
                continue
            feasible.append(shifts)
        workers.append(feasible)
    for indices in c.combinations([len(x) for x in workers]):
        plan = RosterPlan.model_construct(
            shifts=tuple(s for rows, k in zip(workers, indices, strict=True) for s in rows[k])
        )
        try:
            yield p.audit(plan)
        except ArithmeticError:
            continue


def inventory(p: StockNetwork, c: Counter):
    # Enumerate receipts and movements period by period. A sale cannot borrow
    # from a subsequent period and shared capacity is checked before sales.
    h = len(p.nodes[0].items[0].demand)
    if h > 50:
        raise Exhausted
    sizes = {k.id: k.volume for k in p.products}
    items = {(n.id, i.product): i for n in p.nodes for i in n.items}
    moves = [(a, k) for a in p.links for k in sizes]

    def walk(t, stock, arrivals, cost):
        if t == h:
            yield cost
            return
        limits = [
            1 + min(i.order_limit, next(n.capacity for n in p.nodes if n.id == node) // sizes[k])
            if t + i.lead < h
            else 1
            for (node, k), i in items.items()
        ]
        limits.extend(1 + a.capacity // sizes[k] if t + a.lead < h else 1 for a, k in moves)
        for row in c.combinations(limits):
            due = arrivals.copy()
            money = cost
            for key, q in zip(items, row[: len(items)], strict=True):
                i = items[key]
                due[t + i.lead, key] = due.get((t + i.lead, key), 0) + q
                money += q * i.price
            level = {key: v + due.get((t, key), 0) for key, v in stock.items()}
            if any(sum(level[n.id, k] * sizes[k] for k in sizes) > n.capacity for n in p.nodes):
                continue
            space = {a.id: a.capacity for a in p.links}
            for (a, k), q in zip(moves, row[len(items) :], strict=True):
                level[a.source, k] -= q
                space[a.id] -= q * sizes[k]
                event = (t + a.lead, (a.destination, k))
                due[event] = due.get(event, 0) + q
                money += q * a.unit_cost
            if any(v < 0 for v in space.values()):
                continue
            for key, i in items.items():
                level[key] -= i.demand[t]
                money += level[key] * i.holding
            if all(level[key] >= i.safety for key, i in items.items()):
                yield from walk(t + 1, level, due, money)

    yield from walk(0, {key: i.initial for key, i in items.items()}, {}, 0)


def tours(p: PickupDelivery, c: Counter):
    # For a fixed departure band, leaving as early as possible dominates
    # later departures since waiting is allowed at every endpoint.
    if len(p.requests) + len(p.vehicles) > 40:
        raise Exhausted

    def travel(t, i, j):
        for h, band in enumerate(p.traffic):
            if h + 1 < len(p.traffic) and t >= p.traffic[h + 1].start:
                continue
            d = band.minutes[i][j]
            yield max(t, band.start) + d, d

    def visit(vindex, trip, time, node, pending, aboard, cost):
        c.step()
        vehicle = p.vehicles[vindex]
        if node == 0:
            if not pending:
                yield cost
                return
            if vindex + 1 < len(p.vehicles):
                yield from visit(
                    vindex + 1, 0, p.vehicles[vindex + 1].available, 0, pending, aboard, cost
                )
            if trip >= vehicle.trips:
                return
            cost += vehicle.trip_cost
        elif not aboard:
            for t, d in travel(time, node, 0):
                if t <= vehicle.return_by:
                    yield from visit(
                        vindex, trip + 1, t + vehicle.turnaround, 0, pending, aboard, cost + d
                    )
        load = sum(p.requests[k].units for k in aboard)
        for k in pending | aboard:
            request = p.requests[k]
            pickup = k in pending
            if pickup and (
                load + request.units > vehicle.capacity
                or request.eligible is not None
                and vehicle.id not in request.eligible
            ):
                continue
            target = 2 * k + (1 if pickup else 2)
            endpoint = request.pickup if pickup else request.delivery
            for arrival, minutes in travel(time, node, target):
                service = max(arrival, endpoint.earliest)
                if service <= endpoint.latest and service + endpoint.service <= vehicle.return_by:
                    yield from visit(
                        vindex,
                        trip,
                        service + endpoint.service,
                        target,
                        pending - {k},
                        aboard ^ {k},
                        cost + minutes,
                    )

    yield from visit(0, 0, p.vehicles[0].available, 0, set(range(len(p.requests))), set(), 0)


ORACLES = {
    "large_schedule": timetables,
    "pickup_delivery": tours,
    "stock_network": inventory,
    "roster": rosters,
    "recourse": purchases,
}


def certify(p: Industrial, result: IndustrialResult, limit: int = 100000) -> Certificate:
    """Replay a successful result, optionally proving optimality by full enumeration."""
    if limit < 0:
        raise ValueError("Negative enumeration limit")
    require(
        result.task == p.task and result.input_sha256 == digest(p), "Input fingerprint mismatch"
    )
    require(
        result.checked and result.status in ("OPTIMAL", "FEASIBLE") and result.plan is not None,
        "No checked plan",
    )
    plan = PLANS[p.task].model_validate(result.plan)
    value = p.audit(plan)
    if isinstance(p, Recourse):
        require(
            result.evidence.get("denominator") == p.denominator(), "Incorrect expectation scale"
        )
    require(value == result.objective_value, "Claimed cost disagrees with plan")
    require(result.best_bound is None or result.best_bound <= value, "Inconsistent bound")
    if result.status == "OPTIMAL":
        require(result.best_bound == value, "Missing proof bound")
    counter = Counter(limit)
    optimum = None
    if value == 0:
        optimum = 0  # Every supported objective is nonnegative.
    elif limit:
        try:
            optimum = min(ORACLES[p.task](p, counter), default=None)
            require(optimum is not None and optimum <= value, "Oracle contradicts feasible plan")
            if optimum is not None:
                require(
                    result.best_bound is None or result.best_bound <= optimum, "Invalid proof bound"
                )
        except Exhausted:
            pass
    return Certificate(
        task=p.task,
        input_sha256=result.input_sha256,
        objective=value,
        optimality="unverified"
        if optimum is None
        else "verified"
        if optimum == value
        else "suboptimal",
        exact_minimum=optimum,
        states=counter.states,
    )
