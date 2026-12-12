from itertools import pairwise, permutations
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from bdoptimizer import OptimizationEngine, Routes, Routing, check_routes

engine = OptimizationEngine()
p = engine.load(Path(__file__).parents[1] / "examples/routing.json")


def change(**updates):
    return Routing.model_validate(p.model_dump() | updates)


def test_delivery():
    r = engine.solve(p)
    assert r.status == "OPTIMAL" and r.objective_value == 70
    assert r.validation_report.passed
    assert [v.start for v in r.plan.routes[0].visits] == [10, 25]
    assert [x.returned for x in r.plan.routes] == [45, 45]
    first, second = r.plan.routes
    late = first.model_copy(update={"returned": 60})
    bad = first.model_copy(update={"visits": tuple(reversed(first.visits))})
    for routes in [
        (first,),
        (second, first, first),
        (late, second),
        (bad, second),
        (first, first.model_copy(update={"vehicle": "V2"})),
    ]:
        assert not check_routes(p, Routes(routes=routes)).passed
    assert not check_routes(p, r.plan, 0).passed
    assert not check_routes(
        change(vehicles=[v.model_dump() | {"capacity": 3} for v in p.vehicles]), r.plan
    ).passed


def test_invalid_or_impossible():
    with pytest.raises(ValidationError):
        change(travel_minutes=[[0]])
    with pytest.raises(ValidationError):
        change(stops=[p.stops[0].model_dump() | {"earliest": 40}, *p.stops[1:]])
    r = engine.solve(change(vehicles=p.vehicles[:1]))
    assert r.status == "INFEASIBLE" and "shortfall" in r.reason
    assert (
        engine.solve(
            change(vehicles=[v.model_dump() | {"return_by": 44} for v in p.vehicles])
        ).status
        == "INFEASIBLE"
    )


@settings(max_examples=40, deadline=None, derandomize=True)
@given(st.lists(st.integers(0, 12), min_size=16, max_size=16), st.integers(1, 9), st.integers(1, 9))
def test_asymmetric_routes_against_enumeration(times, a, b):
    matrix = [[times[4 * i + j] if i != j else 0 for j in range(4)] for i in range(4)]
    vehicles = [
        v.model_dump() | {"capacity": cap} for v, cap in zip(p.vehicles, (a, b), strict=True)
    ]
    q = change(vehicles=vehicles, travel_minutes=matrix)

    def cost(path, v):
        if sum(q.stops[i - 1].units for i in path) > v.capacity:
            return None
        time = v.available
        for i, j in pairwise((0, *path)):
            stop = q.stops[j - 1]
            time = max(time + matrix[i][j], stop.earliest)
            if time > stop.latest:
                return None
            time += stop.service
        if path and time + matrix[path[-1]][0] > v.return_by:
            return None
        return sum(matrix[i][j] for i, j in pairwise((0, *path, 0)))

    outcomes = []
    for path in permutations((1, 2, 3)):
        for n in range(4):
            x = cost(path[:n], q.vehicles[0])
            y = cost(path[n:], q.vehicles[1])
            if x is not None and y is not None:
                outcomes.append(x + y)
    result = engine.solve(q)
    assert result.status == ("OPTIMAL" if outcomes else "INFEASIBLE")
    assert result.objective_value == min(outcomes, default=None)
