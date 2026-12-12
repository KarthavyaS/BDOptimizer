"""Bind approved objectives to solver expressions and independent measurements."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from ortools.sat.python import cp_model as cp

from .allocation import Allocation, Plan
from .checks import check_allocation
from .compiler import Model, compile_allocation
from .inventory import (
    Inventory,
    InventoryPlan,
    check_inventory,
    compile_inventory,
    decode_inventory,
)
from .policy import CONSTRAINTS, OBJECTIVES, Changeover, Limit, Material, PlanningSpec, Workforce
from .resources import Setup, audit_resources, changeovers, material, workforce
from .routing import Routes, Routing, build_routes, check_routes, decode_routes
from .scheduling import (
    Schedule,
    Scheduling,
    build_schedule,
    check_schedule,
    decode_schedule,
    dispatch,
)

type Decision = Plan | InventoryPlan | Schedule | Routes
type Expr = cp.LinearExpr | int


@dataclass
class Built:
    model: cp.CpModel
    decisions: list[cp.IntVar]
    metrics: dict[str, Expr]
    decode: Callable[[tuple[int, ...]], Decision]
    violations: dict[str, cp.IntVar]


def linear(model: Model):
    m = cp.CpModel()
    x = [m.new_int_var(0, c.upper, f"x{i}") for i, c in enumerate(model.columns)]
    for row in model.rows:
        expr = sum(k * x[i] for i, k in row.terms)
        m.add(expr == row.limit if row.equality else expr <= row.limit).with_name(row.label)
    total = sum(c.cost * v for c, v in zip(model.columns, x, strict=True))
    return m, x, total


def build_allocation(p: Allocation) -> Built:
    model = compile_allocation(p)
    m, x, total = linear(model)
    return Built(
        m,
        x,
        {
            "total_cost": total,
            "shipping_cost": sum(
                c.cost * x[i] for i, c in enumerate(model.columns) if not c.shortage
            ),
            "shortage_units": sum(x[i] for i, c in enumerate(model.columns) if c.shortage),
        },
        model.decode,
        {},
    )


def build_inventory(p: Inventory) -> Built:
    model = compile_inventory(p)
    m, x, total = linear(model)
    return Built(
        m,
        x,
        {
            "total_cost": total,
            "orders": sum(x[2::3]),
            "closing_units": sum(x[1::3]),
            "holding_cost": sum(x[i] * model.columns[i].cost for i in range(1, len(x), 3)),
        },
        partial(decode_inventory, p),
        {},
    )


def build_problem(spec: PlanningSpec, repair: bool = False) -> Built:
    p = spec.problem
    if isinstance(p, Allocation):
        b = build_allocation(p)
    elif isinstance(p, Inventory):
        b = build_inventory(p)
    elif isinstance(p, Routing):
        m, vars_, metrics = build_routes(p)
        b = Built(m, vars_, dict(metrics), partial(decode_routes, p), {})
    else:
        baseline = dispatch(p)
        if baseline:
            try:
                measure(spec, baseline[0])
            except ValueError:
                baseline = None
        schedule = build_schedule(p, baseline, advanced=True)
        changeovers(schedule, p, [r for r in spec.constraints if isinstance(r, Changeover)])
        # Bind resource handlers to this instance. Limits run after all
        # other rules so the setup metric is available in any input order.
        handlers: dict[type, Callable[..., None]] = {
            Workforce: partial(workforce, schedule),
            Material: partial(material, schedule),
        }
        for r in spec.constraints:
            if isinstance(r, (Workforce, Material)):
                handlers[CONSTRAINTS[r.type]](r)
        b = Built(
            schedule.model, schedule.values, schedule.metrics, partial(decode_schedule, p), {}
        )
    if set(b.metrics) != set(OBJECTIVES[p.problem_type]):
        raise RuntimeError("Inconsistent objective registry")
    price = []
    for r in spec.constraints:
        if not isinstance(r, Limit):
            continue
        expr = b.metrics[r.metric]
        if repair and r.relaxation is not None:
            increase = b.model.new_int_var(0, r.relaxation.max_increase, "excess/" + r.id)
            b.model.add_max_equality(increase, [0, expr - r.maximum])
            b.violations[r.id] = increase
            price.append(increase * r.relaxation.cost_per_unit)
        else:
            b.model.add(expr <= r.maximum).with_name(r.id)
    if repair:
        b.metrics["relaxation_cost"] = sum(price)
    return b


def measure(
    spec: PlanningSpec, plan: Decision, repair: bool = False
) -> tuple[dict[str, int], list[Setup], dict[str, int]]:
    """Derive all metrics from the decoded plan, not solver objective variables."""
    p = spec.problem
    setups: list[Setup] = []
    if isinstance(p, Allocation) and isinstance(plan, Plan):
        check = check_allocation(p, plan)
        prices = {l.id: l.unit_cost_minor for l in p.lanes}
        metrics = {
            "total_cost": check.objective,
            "shipping_cost": sum(prices.get(s.lane, 0) * s.units for s in plan.shipments),
            "shortage_units": sum(g.units for g in plan.shortages),
        }
    elif isinstance(p, Inventory) and isinstance(plan, InventoryPlan):
        check = check_inventory(p, plan)
        holding = {
            (item.id, t): d.holding_cost_minor
            for item in p.items
            for t, d in enumerate(item.periods)
        }
        metrics = {
            "total_cost": check.objective,
            "orders": sum(r.ordered > 0 for r in plan.positions),
            "holding_cost": sum(
                holding.get((r.item, r.period), 0) * r.closing for r in plan.positions
            ),
            "closing_units": sum(r.closing for r in plan.positions),
        }
    elif isinstance(p, Routing) and isinstance(plan, Routes):
        check = check_routes(p, plan)
        metrics = {"travel_minutes": check.objective, "vehicles_used": len(plan.routes)}
    elif isinstance(p, Scheduling) and isinstance(plan, Schedule):
        check = check_schedule(p, plan)
        if not check.passed:
            raise ValueError(" | ".join(check.errors))
        errors, setups = audit_resources(p, plan, spec.constraints)
        if errors:
            raise ValueError(" | ".join(errors))
        ends = {a.operation: a.end for a in plan.assignments}
        completion = [ends[j.operations[-1].id] for j in p.jobs]
        late = [
            max(0, t - j.return_minutes - j.due) for t, j in zip(completion, p.jobs, strict=True)
        ]
        metrics = {
            "makespan": max(completion),
            "completion_sum": sum(completion),
            "late_jobs": sum(v > 0 for v in late),
            "weighted_tardiness": sum(v * j.weight for v, j in zip(late, p.jobs, strict=True)),
            "setup_minutes": sum(s.end - s.start for s in setups),
        }
    else:
        raise TypeError("Wrong decision type")
    if not check.passed:
        raise ValueError(" | ".join(check.errors))
    increases = {}
    cost = 0
    for r in spec.constraints:
        if isinstance(r, Limit):
            increase = max(0, metrics[r.metric] - r.maximum)
            if increase:
                if not repair or not r.relaxation or increase > r.relaxation.max_increase:
                    raise ValueError(f"Limit violated: {r.id}")
                increases[r.id] = increase
                cost += increase * r.relaxation.cost_per_unit
    if repair:
        metrics["relaxation_cost"] = cost
    return metrics, setups, increases
