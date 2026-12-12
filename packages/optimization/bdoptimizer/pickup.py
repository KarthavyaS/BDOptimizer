"""Time-dependent paired pickup and delivery with reusable vehicles."""

from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import Contract, Id, Positive, Units, unique
from .industrial import Case, minimize, require, safe
from .run import Budget


class Endpoint(Contract):
    earliest: Units = 0
    latest: Units
    service: Units = 0


class Pair(Contract):
    id: Id
    units: Positive
    pickup: Endpoint
    delivery: Endpoint
    eligible: tuple[Id, ...] | None = None


class Truck(Contract):
    id: Id
    capacity: Positive
    available: Units = 0
    return_by: Positive
    trips: int = Field(default=1, strict=True, ge=1, le=100)
    turnaround: Units = 0
    trip_cost: Units = 0


class Traffic(Contract):
    start: Units
    minutes: tuple[tuple[Units, ...], ...]


class Call(Contract):
    node: Positive
    start: Units
    depart: Units


class Tour(Contract):
    vehicle: Id
    depart: Units
    visits: tuple[Call, ...] = Field(min_length=1)
    returned: Units


class TripPlan(Contract):
    tours: tuple[Tour, ...]


class PickupDelivery(Case):
    task: Literal["pickup_delivery"]
    vehicles: tuple[Truck, ...] = Field(min_length=1)
    requests: tuple[Pair, ...] = Field(min_length=1)
    traffic: tuple[Traffic, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def valid(self) -> Self:
        unique([v.id for v in self.vehicles], "vehicle")
        unique([r.id for r in self.requests], "request")
        starts = [t.start for t in self.traffic]
        if starts[0] or sorted(set(starts)) != starts:
            raise ValueError("Traffic bands must start at zero and strictly increase")
        n = 2 * len(self.requests) + 1
        for b in self.traffic:
            if len(b.minutes) != n or any(
                len(row) != n or row[i] for i, row in enumerate(b.minutes)
            ):
                raise ValueError("Invalid travel matrix")
        for r in self.requests:
            if any(x.earliest > x.latest for x in (r.pickup, r.delivery)) or set(
                r.eligible or ()
            ) - {v.id for v in self.vehicles}:
                raise ValueError("Invalid visit windows or eligibility")
        if any(v.available > v.return_by for v in self.vehicles):
            raise ValueError("Invalid vehicle window")
        safe(
            sum(
                v.trips * (v.trip_cost + sum(sum(map(sum, b.minutes)) for b in self.traffic))
                for v in self.vehicles
            )
        )
        return self

    def optimize(self, clock: Budget):
        m = cp.CpModel()
        endpoints = [e for r in self.requests for e in (r.pickup, r.delivery)]
        n = len(endpoints)
        covered = [[] for _ in self.requests]
        costs = []
        records = []
        for v in self.vehicles:
            prior = None
            for _ in range(min(v.trips, len(self.requests))):
                active = m.new_bool_var("active")
                depart = [m.new_int_var(v.available, v.return_by, "depart") for i in range(n + 1)]
                returned = m.new_int_var(v.available, v.return_by, "returned")
                if prior is not None:
                    used, last = prior
                    m.add_implication(active, used)
                    m.add(depart[0] >= last + v.turnaround).only_enforce_if(active)
                prior = active, returned
                costs.append(active * v.trip_cost)
                arcs = [(0, 0, active.Not())]
                selected = [active]
                rank = [m.new_int_var(0, n, "rank") for i in range(n + 1)]
                load = [m.new_int_var(0, v.capacity, "load") for i in range(n + 1)]
                m.add(load[0] == 0)
                m.add(rank[0] == 0)
                start = [depart[0]]
                for k, r in enumerate(self.requests):
                    present = m.new_bool_var("pair")
                    if r.eligible is not None and v.id not in r.eligible:
                        m.add(present == 0)
                    m.add_implication(present, active)
                    covered[k].append(present)
                    m.add(rank[2 * k + 1] < rank[2 * k + 2]).only_enforce_if(present)
                    for e in (r.pickup, r.delivery):
                        i = len(selected)
                        selected.append(present)
                        arcs.append((i, i, present.Not()))
                        t = m.new_int_var(e.earliest, e.latest, "service")
                        start.append(t)
                        m.add(depart[i] >= t + e.service).only_enforce_if(present)
                edges = {}
                for i in range(n + 1):
                    bands = []
                    for h, b in enumerate(self.traffic):
                        flag = m.new_bool_var("departure_time")
                        m.add(depart[i] >= b.start).only_enforce_if(flag)
                        if h + 1 < len(self.traffic):
                            m.add(depart[i] < self.traffic[h + 1].start).only_enforce_if(flag)
                        bands.append(flag)
                    m.add(sum(bands) == selected[i])
                    for j in range(n + 1):
                        if i == j:
                            continue
                        flag = m.new_bool_var("arc")
                        edges[i, j] = flag
                        arcs.append((i, j, flag))
                        if j:
                            amount = self.requests[(j - 1) // 2].units
                            m.add(
                                load[j] == load[i] + (amount if j % 2 else -amount)
                            ).only_enforce_if(flag)
                            m.add(rank[j] == rank[i] + 1).only_enforce_if(flag)
                        else:
                            m.add(load[i] == 0).only_enforce_if(flag)
                        for band, enabled in zip(self.traffic, bands, strict=True):
                            travel = band.minutes[i][j]
                            taken = m.new_bool_var("priced_arc")
                            m.add_min_equality(taken, [flag, enabled])
                            costs.append(travel * taken)
                            if j:
                                m.add(depart[i] + travel <= start[j]).only_enforce_if(taken)
                            else:
                                m.add(depart[i] + travel == returned).only_enforce_if(taken)
                m.add_circuit(arcs)
                records.append((v.id, active, depart, returned, start, edges))
        for flags in covered:
            m.add_exactly_one(flags)

        def decode(s):
            tours = []
            for vehicle, active, depart, returned, starts, edges in records:
                if not s.value(active):
                    continue
                successor = {i: j for (i, j), flag in edges.items() if s.value(flag)}
                visits = []
                node = successor[0]
                while node:
                    visits.append(
                        Call(node=node, start=s.value(starts[node]), depart=s.value(depart[node]))
                    )
                    node = successor[node]
                tours.append(
                    Tour(
                        vehicle=vehicle,
                        depart=s.value(depart[0]),
                        visits=tuple(visits),
                        returned=s.value(returned),
                    )
                )
            return TripPlan(tours=tuple(tours))

        return minimize(m, sum(costs), clock, decode)

    def audit(self, plan: TripPlan):
        vehicles = {v.id: v for v in self.vehicles}
        available = {v.id: v.available for v in self.vehicles}
        remaining = {v.id: v.trips for v in self.vehicles}
        seen = set()
        total = 0

        def drive(t, i, j):
            return next(b.minutes[i][j] for b in reversed(self.traffic) if t >= b.start)

        for tour in plan.tours:
            require(tour.vehicle in vehicles, "Unknown vehicle")
            v = vehicles[tour.vehicle]
            require(tour.depart >= available[v.id] and remaining[v.id] > 0, "Trip availability")
            remaining[v.id] -= 1
            total += v.trip_cost
            node = load = 0
            time = tour.depart
            onboard = set()
            for call in tour.visits:
                k = call.node
                require(k <= 2 * len(self.requests) and k not in seen, "Invalid or repeated visit")
                seen.add(k)
                r = self.requests[(k - 1) // 2]
                require(r.eligible is None or v.id in r.eligible, "Ineligible vehicle")
                transit = drive(time, node, k)
                total += transit
                if k % 2:
                    onboard.add(r.id)
                    load += r.units
                    e = r.pickup
                else:
                    require(r.id in onboard, "Pair split or reversed")
                    onboard.remove(r.id)
                    load -= r.units
                    e = r.delivery
                require(0 <= load <= v.capacity, "Vehicle load")
                require(
                    max(time + transit, e.earliest) <= call.start <= e.latest
                    and call.depart >= call.start + e.service,
                    "Visit timing",
                )
                node, time = k, call.depart
            back = drive(time, node, 0)
            require(
                not onboard and time + back == tour.returned <= v.return_by, "Invalid depot return"
            )
            total += back
            available[v.id] = tour.returned + v.turnaround
        require(len(seen) == 2 * len(self.requests), "Unserved requests")
        return total
