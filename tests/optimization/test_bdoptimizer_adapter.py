import pytest

from packages.agents.extraction.models import RuleProposal
from packages.ingestion.models import (
    FrozenAssignment,
    Job,
    Machine,
    MachineChoice,
    Operation,
    Outage,
    SchedulingInput,
)
from packages.optimization.diagnostics.diagnostics import diagnose_optimization_result
from packages.optimization.solvers.interface import BDOptimizerEngineAdapter
from packages.optimization.validation.contracts import (
    OptimizationRequest,
    OptimizationResponse,
    scheduling_input_to_engine,
)


def test_missing_due_under_makespan_uses_deadline_then_horizon():
    sched = SchedulingInput(
        horizon=100,
        objective="minimize_makespan",
        machines=[Machine(id="M-01")],
        jobs=[
            Job(
                id="J-DEADLINE",
                due=None,
                deadline=60,
                operations=[Operation(id="OP-1", choices=[MachineChoice(machine="M-01", duration=10)])],
            ),
            Job(
                id="J-HORIZON",
                due=None,
                deadline=None,
                operations=[Operation(id="OP-1", choices=[MachineChoice(machine="M-01", duration=10)])],
            ),
        ],
    )
    engine_sched, op_map = scheduling_input_to_engine(sched)
    assert engine_sched.objective == "makespan"
    assert engine_sched.jobs[0].due == 60
    assert engine_sched.jobs[1].due == 100
    assert op_map == {
        "J-DEADLINE:OP-1": ("J-DEADLINE", "OP-1"),
        "J-HORIZON:OP-1": ("J-HORIZON", "OP-1"),
    }


def test_missing_due_under_weighted_tardiness_rejected():
    sched = SchedulingInput(
        horizon=100,
        objective="weighted_tardiness",
        machines=[Machine(id="M-01")],
        jobs=[
            Job(
                id="J-1",
                due=None,
                operations=[Operation(id="OP-1", choices=[MachineChoice(machine="M-01", duration=10)])],
            )
        ],
    )
    with pytest.raises(ValueError, match="missing due_date"):
        scheduling_input_to_engine(sched)


def test_fractional_weight_rejected_explicitly_and_integer_float_accepted():
    valid = SchedulingInput(
        horizon=100,
        objective="makespan",
        machines=[Machine(id="M-01")],
        jobs=[
            Job(
                id="J-INT",
                due=50,
                weight=2.0,
                operations=[Operation(id="OP-1", choices=[MachineChoice(machine="M-01", duration=10)])],
            )
        ],
    )
    engine_sched, _ = scheduling_input_to_engine(valid)
    assert engine_sched.jobs[0].weight == 2

    invalid = SchedulingInput(
        horizon=100,
        objective="makespan",
        machines=[Machine(id="M-01")],
        jobs=[
            Job(
                id="J-FRAC",
                due=50,
                weight=1.5,
                operations=[Operation(id="OP-1", choices=[MachineChoice(machine="M-01", duration=10)])],
            )
        ],
    )
    with pytest.raises(ValueError, match="fractional weight"):
        scheduling_input_to_engine(invalid)


def test_shared_operation_ids_across_jobs_and_frozen_assignment_solved_end_to_end():
    sched = SchedulingInput(
        horizon=100,
        objective="minimize_makespan",
        machines=[Machine(id="M-01", outages=[Outage(start=20, end=30)]), Machine(id="M-02")],
        jobs=[
            Job(
                id="J-01",
                release=0,
                due=None,
                deadline=60,
                operations=[
                    Operation(id="OP-01", choices=[MachineChoice(machine="M-01", duration=15)]),
                ],
            ),
            Job(
                id="J-02",
                release=0,
                due=None,
                deadline=None,
                operations=[
                    Operation(
                        id="OP-01",
                        choices=[
                            MachineChoice(machine="M-01", duration=12),
                            MachineChoice(machine="M-02", duration=12),
                        ],
                    ),
                ],
            ),
        ],
        frozen=[FrozenAssignment(operation="J-01:OP-01", machine="M-01", start=0, end=15)],
    )
    req = OptimizationRequest(
        problem_type="scheduling",
        objective="minimize_makespan",
        input_data=sched,
        extracted_rules=[
            RuleProposal(
                problem_type="scheduling",
                constraint_type="frozen_assignment",
                severity="hard",
                parameters={"job_id": "J-01", "operation_id": "OP-01"},
                source_text="Freeze J-01:OP-01 on M-01 at 0..15",
            )
        ],
    )
    resp = BDOptimizerEngineAdapter().solve(req)
    assert resp.status == "optimal"
    assert resp.objective_value == 15.0
    assert resp.solver_metadata["extracted_rules_count"] == 1
    by_pair = {(a["job_id"], a["operation_id"]): a for a in resp.solution["assignments"]}
    assert by_pair[("J-01", "OP-01")]["machine_id"] == "M-01"
    assert by_pair[("J-01", "OP-01")]["start"] == 0
    assert by_pair[("J-01", "OP-01")]["end"] == 15
    assert ("J-02", "OP-01") in by_pair

    diag = diagnose_optimization_result(req, resp)
    assert diag.is_feasible is True
    assert diag.violations == []


def test_diagnostics_delegates_return_minutes_and_deadline_to_check_schedule():
    sched = SchedulingInput(
        horizon=100,
        objective="makespan",
        machines=[Machine(id="M-01")],
        jobs=[
            Job(
                id="J-01",
                due=30,
                deadline=35,
                return_minutes=5,
                operations=[Operation(id="OP-01", choices=[MachineChoice(machine="M-01", duration=40)])],
            )
        ],
    )
    req = OptimizationRequest(problem_type="scheduling", objective="makespan", input_data=sched)
    # Completes at 40; delivered = 40 - 5 = 35 <= deadline 35 -> feasible in bdoptimizer!
    ok_resp = OptimizationResponse(
        problem_type="scheduling",
        status="optimal",
        solution={
            "makespan": 40,
            "assignments": [
                {"job_id": "J-01", "operation_id": "OP-01", "machine_id": "M-01", "start": 0, "end": 40}
            ],
        },
    )
    ok_diag = diagnose_optimization_result(req, ok_resp)
    assert ok_diag.is_feasible is True

    # Completes at 41 -> delivered = 36 > deadline 35 -> contract violation via check_schedule
    bad_resp = OptimizationResponse(
        problem_type="scheduling",
        status="feasible",
        solution={
            "makespan": 41,
            "assignments": [
                {"job_id": "J-01", "operation_id": "OP-01", "machine_id": "M-01", "start": 1, "end": 41}
            ],
        },
    )
    bad_diag = diagnose_optimization_result(req, bad_resp)
    assert bad_diag.is_feasible is False
    assert any(v.constraint_type == "contractual_deadline" for v in bad_diag.violations)


def test_adapter_solves_allocation_inventory_and_routing():
    adapter = BDOptimizerEngineAdapter()

    alloc_req = OptimizationRequest(
        problem_type="allocation",
        objective="minimize_cost",
        input_data={
            "currency": "INR",
            "supplies": [{"id": "W1", "product": "P1", "units": 10}],
            "demands": [{"id": "D1", "product": "P1", "units": 6}],
            "lanes": [{"id": "L1", "source": "W1", "demand": "D1", "unit_cost_minor": 100}],
        },
    )
    alloc_resp = adapter.solve(alloc_req)
    assert alloc_resp.status == "optimal"
    assert alloc_resp.objective_value == 600.0
    assert diagnose_optimization_result(alloc_req, alloc_resp).is_feasible is True

    inv_req = OptimizationRequest(
        problem_type="inventory",
        objective="minimize_cost",
        input_data={
            "currency": "INR",
            "storage_capacity": 500,
            "items": [
                {
                    "id": "SKU1",
                    "initial": 100,
                    "lead_periods": 1,
                    "periods": [
                        {"demand": 40, "max_order": 100, "unit_cost_minor": 10},
                        {"demand": 40, "max_order": 100, "unit_cost_minor": 10},
                    ],
                }
            ],
        },
    )
    inv_resp = adapter.solve(inv_req)
    assert inv_resp.status == "optimal"
    assert diagnose_optimization_result(inv_req, inv_resp).is_feasible is True

    route_req = OptimizationRequest(
        problem_type="routing",
        objective="minimize_travel_time",
        input_data={
            "vehicles": [{"id": "V1", "capacity": 50, "return_by": 100}],
            "stops": [{"id": "S1", "units": 20, "latest": 60}],
            "travel_minutes": [[0, 15], [15, 0]],
        },
    )
    route_resp = adapter.solve(route_req)
    assert route_resp.status == "optimal"
    assert route_resp.objective_value == 30.0
    assert diagnose_optimization_result(route_req, route_resp).is_feasible is True
