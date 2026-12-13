import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_OPT_DIR = Path(__file__).resolve().parents[1]
if str(_OPT_DIR) not in sys.path:
    sys.path.insert(0, str(_OPT_DIR))

from bdoptimizer.checks import check_allocation  # noqa: E402
from bdoptimizer.inventory import InventoryPlan, check_inventory  # noqa: E402
from bdoptimizer.routing import Routes, check_routes  # noqa: E402
from bdoptimizer.scheduling import (  # noqa: E402
    Assignment as EngineAssignment,
    Schedule as EngineSchedule,
    Scheduling as EngineScheduling,
    check_schedule,
)
from bdoptimizer.allocation import Plan as AllocationPlan  # noqa: E402
from pydantic import BaseModel, Field, ValidationError

from packages.ingestion.models import SchedulingInput
from packages.optimization.validation.contracts import (
    ConstraintViolation,
    OptimizationRequest,
    OptimizationResponse,
    ProblemType,
    SolverStatus,
    optimization_request_to_engine_problem,
    scheduling_input_to_engine,
)


class DiagnosticReport(BaseModel):
    """Deterministic post-solve diagnostic summary grounded in solver output."""

    problem_type: ProblemType
    solver_status: SolverStatus
    is_feasible: bool
    has_solution: bool
    objective_name: str | None = None
    objective_value: float | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    violations: list[ConstraintViolation] = Field(default_factory=list)
    infeasibility_reasons: list[str] = Field(default_factory=list)
    summary_points: list[str] = Field(default_factory=list)


def _classify_check_error(
    error_text: str,
    engine_scheduling: EngineScheduling,
    assignments_by_machine: dict[str, list[tuple[int, int]]],
    assignment_details: dict[str, tuple[str, int, int]],
) -> ConstraintViolation:
    if error_text.startswith("Moved frozen operation "):
        op = error_text.removeprefix("Moved frozen operation ").strip()
        return ConstraintViolation(
            constraint_type="frozen_assignment",
            message=error_text,
            entity_id=op,
        )
    if error_text.startswith("Missed hard deadline for "):
        job_id = error_text.removeprefix("Missed hard deadline for ").strip()
        return ConstraintViolation(
            constraint_type="contractual_deadline",
            message=error_text,
            entity_id=job_id,
        )
    if error_text.startswith("Invalid machine or duration on "):
        op = error_text.removeprefix("Invalid machine or duration on ").strip()
        choice_machines = {
            c.machine
            for j in engine_scheduling.jobs
            for o in j.operations
            if o.id == op
            for c in o.choices
        }
        assigned = assignment_details.get(op)
        ctype = (
            "machine_eligibility"
            if assigned and assigned[0] not in choice_machines
            else "processing_duration"
        )
        return ConstraintViolation(constraint_type=ctype, message=error_text, entity_id=op)
    if error_text.startswith("Timing violation on "):
        op = error_text.removeprefix("Timing violation on ").strip()
        assigned = assignment_details.get(op)
        ctype = "timing_violation"
        if assigned:
            _, start, end = assigned
            if end > engine_scheduling.horizon:
                ctype = "planning_horizon"
            else:
                job = next(
                    (j for j in engine_scheduling.jobs if any(o.id == op for o in j.operations)),
                    None,
                )
                if job and start < job.release:
                    ctype = "job_availability"
                else:
                    ctype = "operation_precedence"
        return ConstraintViolation(constraint_type=ctype, message=error_text, entity_id=op)
    if error_text.startswith("Overlap on "):
        machine_id = error_text.removeprefix("Overlap on ").strip()
        machine = next((m for m in engine_scheduling.machines if m.id == machine_id), None)
        intervals = assignments_by_machine.get(machine_id, [])
        overlaps_outage = bool(
            machine
            and any(
                start < outage.end and outage.start < end
                for start, end in intervals
                for outage in machine.outages
            )
        )
        return ConstraintViolation(
            constraint_type="machine_maintenance" if overlaps_outage else "machine_non_overlap",
            message=error_text,
            entity_id=machine_id,
        )
    return ConstraintViolation(constraint_type="schedule_validation", message=error_text)


def _diagnose_scheduling_solution(
    scheduling_input: SchedulingInput,
    solution: dict[str, Any],
    objective_override: str | None = None,
) -> tuple[dict[str, Any], list[ConstraintViolation], list[str]]:
    engine_scheduling, op_id_map = scheduling_input_to_engine(
        scheduling_input,
        objective_override=objective_override,
    )
    assignments_raw = solution.get("assignments", [])

    engine_assignments: list[EngineAssignment] = []
    structural_violations: list[ConstraintViolation] = []
    machine_busy: dict[str, list[tuple[int, int]]] = defaultdict(list)
    assignment_details: dict[str, tuple[str, int, int]] = {}
    job_completion: dict[str, int] = {}

    unique_op_lookup: dict[str, list[str]] = defaultdict(list)
    for engine_op_id, (_, raw_op_id) in op_id_map.items():
        unique_op_lookup[raw_op_id].append(engine_op_id)

    for item in assignments_raw:
        job_id = str(item.get("job_id", "")).strip()
        op_id = str(item.get("operation_id", "")).strip()
        raw_operation = str(item.get("operation", "")).strip()
        machine_id = str(item.get("machine_id") or item.get("machine") or "").strip()
        start = item.get("start")
        end = item.get("end")

        if raw_operation and raw_operation in op_id_map:
            engine_op_id = raw_operation
            resolved_job_id = op_id_map[raw_operation][0]
        elif job_id and op_id:
            engine_op_id = f"{job_id}:{op_id}"
            resolved_job_id = job_id
        elif raw_operation and ":" in raw_operation:
            engine_op_id = raw_operation
            resolved_job_id = raw_operation.split(":", 1)[0]
        elif op_id and len(unique_op_lookup.get(op_id, [])) == 1:
            engine_op_id = unique_op_lookup[op_id][0]
            resolved_job_id = op_id_map[engine_op_id][0]
        else:
            engine_op_id = raw_operation or f"{job_id}:{op_id}".strip(":")
            resolved_job_id = job_id

        if (
            not isinstance(start, int)
            or isinstance(start, bool)
            or not isinstance(end, int)
            or isinstance(end, bool)
            or end <= start
            or not machine_id
            or not engine_op_id
        ):
            structural_violations.append(
                ConstraintViolation(
                    constraint_type="processing_duration",
                    message=f"Invalid assignment [{start}, {end}) on '{machine_id}' for '{engine_op_id}'.",
                    entity_id=engine_op_id or None,
                )
            )
            continue

        try:
            engine_assignments.append(
                EngineAssignment(
                    operation=engine_op_id,
                    machine=machine_id,
                    start=start,
                    end=end,
                )
            )
        except ValidationError as exc:
            structural_violations.append(
                ConstraintViolation(
                    constraint_type="schedule_validation",
                    message=str(exc),
                    entity_id=engine_op_id or None,
                )
            )
            continue

        machine_busy[machine_id].append((start, end))
        assignment_details[engine_op_id] = (machine_id, start, end)
        if resolved_job_id:
            job_completion[resolved_job_id] = max(job_completion.get(resolved_job_id, 0), end)

    # Delegate authoritative feasibility & objective checking to bdoptimizer.scheduling.check_schedule.
    violations = list(structural_violations)
    engine_schedule = EngineSchedule(assignments=tuple(engine_assignments))
    check = check_schedule(engine_scheduling, engine_schedule)
    for err in check.errors:
        violations.append(
            _classify_check_error(
                err,
                engine_scheduling,
                machine_busy,
                assignment_details,
            )
        )

    # Separate business KPI diagnostics.
    job_lookup = {job.id: job for job in scheduling_input.jobs}
    machine_lookup = {machine.id: machine for machine in scheduling_input.machines}
    makespan = max(job_completion.values(), default=0)
    tardy_jobs = [
        jid
        for jid, completion in job_completion.items()
        if jid in job_lookup
        and job_lookup[jid].due is not None
        and (completion - (job_lookup[jid].return_minutes or 0)) > job_lookup[jid].due
    ]
    horizon = scheduling_input.horizon or max(makespan, 1)
    utilization = {
        mid: round(sum(end - start for start, end in machine_busy[mid]) / horizon, 4)
        for mid in machine_lookup
    }

    metrics = {
        "assigned_operations": len(assignments_raw),
        "makespan": solution.get("makespan", makespan),
        "authoritative_objective": check.objective,
        "job_completion_times": job_completion,
        "tardy_jobs": tardy_jobs,
        "machine_utilization": utilization,
    }
    summary_points = [
        f"Scheduled {len(assignments_raw)} operation(s) across {len(machine_lookup)} machine(s) with makespan {metrics['makespan']}."
    ]
    if tardy_jobs:
        summary_points.append(f"Tardy jobs relative to preferred due dates: {tardy_jobs}.")
    if violations:
        summary_points.append(f"Detected {len(violations)} constraint violation(s) in solver output.")

    return metrics, violations, summary_points


def diagnose_optimization_result(
    request: OptimizationRequest,
    response: OptimizationResponse,
) -> DiagnosticReport:
    """
    Inspect the optimization engine's response and produce deterministic diagnostics,
    delegating authoritative feasibility validation to bdoptimizer checkers.
    """
    violations = list(response.violations)
    infeasibility_reasons = list(response.infeasibility_reasons)
    summary_points: list[str] = []
    metrics: dict[str, Any] = {}

    if response.status == "not_implemented":
        summary_points.append(
            response.error_message
            or "Optimization engine solver is not implemented yet; no solution was computed."
        )
        return DiagnosticReport(
            problem_type=response.problem_type,
            solver_status=response.status,
            is_feasible=False,
            has_solution=False,
            objective_name=response.objective_name or request.objective,
            objective_value=None,
            metrics=metrics,
            violations=violations,
            infeasibility_reasons=infeasibility_reasons,
            summary_points=summary_points,
        )

    if response.status in ("infeasible", "invalid_input", "error"):
        if response.error_message:
            summary_points.append(response.error_message)
        for reason in infeasibility_reasons:
            summary_points.append(f"Infeasibility reason: {reason}")
        if not summary_points:
            summary_points.append(f"Optimization ended with status '{response.status}'.")
        return DiagnosticReport(
            problem_type=response.problem_type,
            solver_status=response.status,
            is_feasible=False,
            has_solution=False,
            objective_name=response.objective_name or request.objective,
            objective_value=response.objective_value,
            metrics=metrics,
            violations=violations,
            infeasibility_reasons=infeasibility_reasons,
            summary_points=summary_points,
        )

    has_solution = response.solution is not None
    if has_solution and response.problem_type == "scheduling":
        scheduling_input = (
            request.input_data
            if isinstance(request.input_data, SchedulingInput)
            else SchedulingInput.model_validate(request.input_data)
        )
        metrics, detected_violations, sched_points = _diagnose_scheduling_solution(
            scheduling_input,
            response.solution or {},
            objective_override=request.objective,
        )
        violations.extend(detected_violations)
        summary_points.extend(sched_points)
    elif has_solution:
        try:
            problem, _ = optimization_request_to_engine_problem(request)
            sol_dict = response.solution or {}
            check = None
            if response.problem_type == "allocation" and "shipments" in sol_dict:
                check = check_allocation(problem, AllocationPlan.model_validate(sol_dict))
            elif response.problem_type == "inventory" and "positions" in sol_dict:
                check = check_inventory(problem, InventoryPlan.model_validate(sol_dict))
            elif response.problem_type == "routing" and "routes" in sol_dict:
                check = check_routes(problem, Routes.model_validate(sol_dict))
            if check is not None:
                for err in check.errors:
                    violations.append(
                        ConstraintViolation(constraint_type="plan_validation", message=err)
                    )
                metrics["authoritative_objective"] = check.objective
        except (ValueError, ValidationError) as exc:
            violations.append(
                ConstraintViolation(constraint_type="plan_validation", message=str(exc))
            )

        metrics["solution_keys"] = sorted((response.solution or {}).keys())
        summary_points.append(
            f"Optimization finished with status '{response.status}' and objective value {response.objective_value}."
        )

    return DiagnosticReport(
        problem_type=response.problem_type,
        solver_status=response.status,
        is_feasible=has_solution and len(violations) == 0,
        has_solution=has_solution,
        objective_name=response.objective_name or request.objective,
        objective_value=response.objective_value,
        metrics=metrics,
        violations=violations,
        infeasibility_reasons=infeasibility_reasons,
        summary_points=summary_points,
    )
