from packages.ingestion.models import (
    Job,
    Machine,
    MachineChoice,
    Operation,
    Outage,
    SchedulingInput,
)
from packages.optimization.diagnostics.diagnostics import diagnose_optimization_result
from packages.optimization.solvers.interface import UnimplementedOptimizationEngine
from packages.optimization.validation.contracts import (
    OptimizationRequest,
    OptimizationResponse,
    validate_optimization_request,
)


def _sample_scheduling_request() -> OptimizationRequest:
    scheduling_input = SchedulingInput(
        horizon=100,
        objective="minimize_makespan",
        machines=[Machine(id="M-01", outages=[Outage(start=20, end=30)])],
        jobs=[
            Job(
                id="J-01",
                release=0,
                due=35,
                deadline=50,
                operations=[
                    Operation(
                        id="OP-01",
                        choices=[MachineChoice(machine="M-01", duration=15)],
                    )
                ],
            )
        ],
    )
    return OptimizationRequest(
        problem_type="scheduling",
        objective="minimize_makespan",
        input_data=scheduling_input,
    )


def test_unimplemented_engine_returns_not_implemented():
    req = _sample_scheduling_request()
    validation = validate_optimization_request(req)
    assert validation.status == "ready_for_formulation"

    response = UnimplementedOptimizationEngine().solve(req)
    assert response.status == "not_implemented"
    assert response.solution is None

    diag = diagnose_optimization_result(req, response)
    assert diag.has_solution is False
    assert diag.is_feasible is False


def test_diagnostics_detects_metrics_and_outage_violation():
    req = _sample_scheduling_request()
    # Suppose a solver returned an invalid assignment overlapping outage [20, 30)
    response = OptimizationResponse(
        problem_type="scheduling",
        status="feasible",
        objective_name="minimize_makespan",
        objective_value=40.0,
        solution={
            "makespan": 40,
            "assignments": [
                {
                    "job_id": "J-01",
                    "operation_id": "OP-01",
                    "machine_id": "M-01",
                    "start": 25,
                    "end": 40,
                }
            ],
        },
    )

    diag = diagnose_optimization_result(req, response)
    assert diag.has_solution is True
    assert diag.is_feasible is False
    assert diag.metrics["makespan"] == 40
    assert diag.metrics["tardy_jobs"] == ["J-01"]
    assert any(v.constraint_type == "machine_maintenance" for v in diag.violations)


def test_diagnostics_detects_frozen_violation():
    from packages.ingestion.models import FrozenAssignment

    scheduling_input = SchedulingInput(
        horizon=100,
        objective="minimize_makespan",
        machines=[Machine(id="M-01"), Machine(id="M-02")],
        jobs=[
            Job(
                id="J-01",
                operations=[
                    Operation(
                        id="OP-01",
                        choices=[
                            MachineChoice(machine="M-01", duration=15),
                            MachineChoice(machine="M-02", duration=15),
                        ],
                    )
                ],
            )
        ],
        frozen=[FrozenAssignment(operation="J-01:OP-01", machine="M-01", start=0, end=15)],
    )
    req = OptimizationRequest(
        problem_type="scheduling",
        objective="minimize_makespan",
        input_data=scheduling_input,
    )
    response = OptimizationResponse(
        problem_type="scheduling",
        status="optimal",
        solution={
            "makespan": 15,
            "assignments": [
                {
                    "job_id": "J-01",
                    "operation_id": "OP-01",
                    "machine_id": "M-02",
                    "start": 0,
                    "end": 15,
                }
            ],
        },
    )

    diag = diagnose_optimization_result(req, response)
    assert diag.is_feasible is False
    assert any(v.constraint_type == "frozen_assignment" for v in diag.violations)
