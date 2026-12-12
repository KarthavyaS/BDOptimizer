from itertools import product
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bdoptimizer import OptimizationEngine
from bdoptimizer.inventory import Inventory, InventoryPlan, check_inventory

engine = OptimizationEngine()
p = engine.load(Path(__file__).parents[1] / "examples/inventory.json")


@pytest.mark.parametrize("backend", ["highs", "cp_sat"])
def test_buy_early(backend):
    r = engine.solve(p, solver=backend)
    assert r.status == "OPTIMAL"
    assert r.objective_value == 900
    assert [x.ordered for x in r.plan.positions] == [8, 0, 0]
    assert [x.closing for x in r.plan.positions] == [0, 5, 1]
    assert not check_inventory(p, InventoryPlan(positions=r.plan.positions[:1])).passed
    assert not check_inventory(p, r.plan, 901).passed
    item = p.items[0].model_dump()
    for changes in (
        {"items": [item | {"initial": 1}]},
        {"storage_capacity": 3},
        {"items": [item, item | {"id": "tea2"}], "storage_capacity": 7},
    ):
        assert (
            engine.solve(Inventory.model_validate(p.model_dump() | changes), solver=backend).status
            == "INFEASIBLE"
        )


@settings(max_examples=40, deadline=None, derandomize=True)
@given(st.lists(st.integers(0, 3), min_size=3, max_size=3), st.integers(0, 1), st.integers(0, 6))
def test_replenishment_oracle(demand, lead, space):
    costs = [2, 1, 4]
    periods = [
        {
            "demand": v,
            "max_order": 3,
            "unit_cost_minor": costs[t],
            "setup_cost_minor": 2,
            "holding_cost_minor": 1,
            "receipts": int(t == 1),
        }
        for t, v in enumerate(demand)
    ]
    problem = Inventory.model_validate(
        {
            "problem_type": "inventory",
            "currency": "INR",
            "storage_capacity": space,
            "items": [{"id": "tea", "initial": 2, "lead_periods": lead, "periods": periods}],
        }
    )
    feasible = []
    for orders in product(range(4), repeat=3):
        if lead and orders[2]:
            continue
        level = 2
        total = 0
        for t, q in enumerate(orders):
            level += int(t == 1) + (orders[t - lead] if t >= lead else 0)
            if not demand[t] <= level <= space:
                break
            level -= demand[t]
            total += q * costs[t] + 2 * (q > 0) + level
        else:
            feasible.append(total)
    for backend in ("highs", "cp_sat"):
        result = engine.solve(problem, solver=backend)
        assert result.status == ("OPTIMAL" if feasible else "INFEASIBLE")
        assert result.objective_value == min(feasible, default=None)
