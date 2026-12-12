"""Small single-depot delivery fleets. One optional circuit per vehicle."""

from typing import Literal, Self

from ortools.sat.python import cp_model as cp
from pydantic import Field, model_validator

from .core import MAX_TOTAL, Check, Contract, Id, Options, Positive, Report, Units, unique
from .solvers import Outcome, run_cp


class Vehicle(Contract):
    id: Id
    capacity: Positive
    available: Units = 0
    return_by: Positive


class Stop(Contract):
    id: Id
    units: Positive
    earliest: Units = 0
    latest: Units
    service: Units = 0


class Routing(Contract):
    problem_type: Literal["routing"]
    schema_version: Literal["1.0"] = "1.0"
    vehicles: tuple[Vehicle, ...] = Field(min_length=1)
    stops: tuple[Stop, ...] = Field(min_length=1)
    travel_minutes: tuple[tuple[Units, ...], ...]

    @model_validator(mode="after")
    def validate_network(self) -> Self:
        unique([s.id for s in self.stops], "stop")
        unique([v.id for v in self.vehicles], "vehicle")
        n = 1 + len(self.stops)
        if len(self.travel_minutes) != n or any(
            len(row) != n or row[i] != 0 for i, row in enumerate(self.travel_minutes)
        ):
            raise ValueError("Expected square travel matrix with depot first and zero diagonal")
        if any(s.latest < s.earliest for s in self.stops) or any(
            v.return_by < v.available for v in self.vehicles
        ):
            raise ValueError("Invalid time window")
        if sum(map(sum, self.travel_minutes)) * len(self.vehicles) > MAX_TOTAL:
            raise ValueError("Travel objective exceeds safe range")
        return self


class Visit(Contract):
    stop: Id
    start: Units


class Route(Contract):
    vehicle: Id
    visits: tuple[Visit, ...] = Field(min_length=1)
    returned: Units


class Routes(Contract):
    routes: tuple[Route, ...]


class RoutingResult(Report):
    plan: Routes | None = None
    objective: Literal["travel_minutes"] = "travel_minutes"


def solve_routes(p: Routing, options: Options) -> Outcome:
    shortage = sum(s.units for s in p.stops) - sum(v.capacity for v in p.vehicles)
    if shortage > 0:
        return Outcome("INFEASIBLE", f"Fleet capacity shortfall of {shortage} units")
    m, successors, metrics = build_routes(p)
    m.minimize(metrics["travel_minutes"])
    return run_cp(m, successors, options)


class Depot(Contract):
    vehicle: Id
    outbound: tuple[Units, ...]
    inbound: tuple[Units, ...]
    activation_minutes: Units = 0
    eligible: tuple[Id, ...] | None = None


def drive(p: Routing, depot: Depot | None, i: int, j: int) -> int:
    if depot and not i and j:
        return depot.outbound[j - 1]
    if depot and i and not j:
        return depot.inbound[i - 1]
    return p.travel_minutes[i][j]


def build_routes(
    p: Routing, depots: tuple[Depot, ...] = (), pairs: tuple[tuple[str, str], ...] = ()
):
    m = cp.CpModel()
    fleet = []
    n = len(p.stops) + 1
    times = [m.new_int_var(s.earliest, s.latest, s.id) for s in p.stops]
    assigned = [[] for _ in p.stops]
    successors = []
    travel = []
    positions = {s.id: i for i, s in enumerate(p.stops)}
    rank = [m.new_int_var(1, n, "rank") for _ in p.stops] if pairs else []
    for v in p.vehicles:
        depot = next((d for d in depots if d.vehicle == v.id), None)
        active = m.new_bool_var(v.id)
        fleet.append(active)
        if depot:
            travel.append(active * depot.activation_minutes)
        arcs = [(0, 0, active.Not())]
        load = []
        for i, s in enumerate(p.stops):
            present = m.new_bool_var(f"{v.id}/{s.id}")
            m.add_implication(present, active)
            arcs.append((i + 1, i + 1, present.Not()))
            assigned[i].append(present)
            if depot and depot.eligible is not None and s.id not in depot.eligible:
                m.add(present == 0)
            load.append(present * s.units)
        for a, b in pairs:
            m.add(assigned[positions[a]][-1] == assigned[positions[b]][-1])
        m.add(sum(load) <= v.capacity)
        for i, row in enumerate(p.travel_minutes):
            outgoing = []
            departure = v.available if i == 0 else times[i - 1] + p.stops[i - 1].service
            for j in range(len(row)):
                minutes = drive(p, depot, i, j)
                if i == j:
                    continue
                arc = m.new_bool_var(f"{v.id}/{i}/{j}")
                if pairs and i and j:
                    m.add(rank[i - 1] < rank[j - 1]).only_enforce_if(arc)
                arcs.append((i, j, arc))
                outgoing.append(j * arc)
                travel.append(minutes * arc)
                limit = v.return_by if j == 0 else times[j - 1]
                m.add(departure + minutes <= limit).only_enforce_if(arc)
            successor = m.new_int_var(0, n - 1, "next")
            m.add(successor == sum(outgoing))
            successors.append(successor)
        m.add_circuit(arcs)
    for a, b in pairs:
        m.add(rank[positions[a]] < rank[positions[b]])
    for choices in assigned:
        m.add_exactly_one(choices)
    return m, successors, {"travel_minutes": sum(travel), "vehicles_used": sum(fleet)}


def decode_routes(p: Routing, values: tuple[int, ...], depots: tuple[Depot, ...] = ()) -> Routes:
    # Reconstruct earliest feasible service starts along the selected arcs.
    n = len(p.stops) + 1
    if len(values) != n * len(p.vehicles):
        raise ValueError("Invalid successor count")
    routes = []
    for k, v in enumerate(p.vehicles):
        depot = next((d for d in depots if d.vehicle == v.id), None)
        row = values[k * n : k * n + n]
        node = 0
        visited = set()
        clock = v.available
        visits = []
        while row[node]:
            target = row[node]
            if target in visited or not 0 < target < n:
                raise ValueError("Invalid circuit")
            visited.add(target)
            stop = p.stops[target - 1]
            start = max(clock + drive(p, depot, node, target), stop.earliest)
            visits.append(Visit(stop=stop.id, start=start))
            clock = start + stop.service
            node = target
        if visits:
            routes.append(
                Route(vehicle=v.id, visits=tuple(visits), returned=clock + drive(p, depot, node, 0))
            )
    return Routes(routes=tuple(routes))


def check_routes(
    p: Routing,
    plan: Routes,
    claimed: int | None = None,
    depots: tuple[Depot, ...] = (),
    pairs: tuple[tuple[str, str], ...] = (),
) -> Check:
    vehicles = {v.id: v for v in p.vehicles}
    stops = {s.id: (i, s) for i, s in enumerate(p.stops, 1)}
    errors = []
    duration = 0
    for route in plan.routes:
        v = vehicles.pop(route.vehicle, None)
        if v is None:
            errors.append(f"Unknown or repeated vehicle {route.vehicle}")
            continue
        depot = next((d for d in depots if d.vehicle == v.id), None)
        seq = [visit.stop for visit in route.visits]
        for a, b in pairs:
            if (a in seq or b in seq) and (
                a not in seq or b not in seq or seq.index(a) >= seq.index(b)
            ):
                errors.append("Invalid visit precedence")
        if depot:
            duration += depot.activation_minutes
            if depot.eligible is not None and set(seq) - set(depot.eligible):
                errors.append("Ineligible vehicle")
        previous = 0
        ready = v.available
        payload = 0
        for visit in route.visits:
            stop = stops.pop(visit.stop, None)
            if stop is None:
                errors.append(f"Unknown or repeated stop {visit.stop}")
                continue
            i, s = stop
            drive = (
                depot.outbound[i - 1] if depot and previous == 0 else p.travel_minutes[previous][i]
            )
            duration += drive
            if not s.earliest <= visit.start <= s.latest or visit.start < ready + drive:
                errors.append(f"Invalid service time at {s.id}")
            payload += s.units
            ready = visit.start + s.service
            previous = i
        drive = depot.inbound[previous - 1] if depot and previous else p.travel_minutes[previous][0]
        duration += drive
        if not ready + drive <= route.returned <= v.return_by:
            errors.append(f"Invalid depot return for {v.id}")
        if payload > v.capacity:
            errors.append(f"Payload exceeded on {v.id}")
    errors.extend(f"Missing stop {s}" for s in stops)
    if claimed is not None and claimed != duration:
        errors.append("Route objective mismatch")
    return Check(errors=tuple(errors), objective=duration)
