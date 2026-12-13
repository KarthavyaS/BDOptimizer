import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

_OPT_DIR = Path(__file__).resolve().parents[2] / "optimization"
if str(_OPT_DIR) not in sys.path:
    sys.path.insert(0, str(_OPT_DIR))

from bdoptimizer.allocation import Allocation  # noqa: E402
from bdoptimizer.inventory import Inventory  # noqa: E402
from bdoptimizer.routing import Routing  # noqa: E402
from bdoptimizer.scheduling import (  # noqa: E402
    Assignment as EngineAssignment,
    Choice as EngineChoice,
    Job as EngineJob,
    Machine as EngineMachine,
    Operation as EngineOperation,
    Scheduling as EngineScheduling,
    Window as EngineWindow,
)

from packages.agents.extraction.models import RuleProposal
from packages.agents.requirements.agent import check_requirements
from packages.agents.requirements.models import RequirementsResult
from packages.ingestion.models import SchedulingInput

ProblemType = Literal["allocation", "inventory", "routing", "scheduling"]

SolverStatus = Literal[
    "optimal",
    "feasible",
    "infeasible",
    "invalid_input",
    "error",
    "not_implemented",
]

SCHEDULING_OBJECTIVE_MAP: dict[str, Literal["weighted_tardiness", "makespan"]] = {
    "makespan": "makespan",
    "minimize_makespan": "makespan",
    "weighted_tardiness": "weighted_tardiness",
    "minimize_weighted_tardiness": "weighted_tardiness",
}


class ConstraintViolation(BaseModel):
    """Structured constraint violation reported by the solver or post-solve diagnostics."""

    constraint_type: str
    message: str
    entity_id: str | None = None


class OptimizationRequest(BaseModel):
    """
    Documented contract passed from the Planning/Coordination layer
    to the optimization engine.
    """

    problem_type: ProblemType
    objective: str | None = None
    input_data: SchedulingInput | dict[str, Any]
    extracted_rules: list[RuleProposal] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    def as_engine_dict(self) -> dict[str, Any]:
        """Serialize input_data to a plain dictionary matching the engine schema."""
        if isinstance(self.input_data, SchedulingInput):
            return self.input_data.model_dump()
        return dict(self.input_data)


class OptimizationResponse(BaseModel):
    """
    Documented contract returned by the optimization engine to Planning,
    Diagnostics, and the Analyst result interpreter.
    """

    problem_type: ProblemType
    status: SolverStatus
    objective_name: str | None = None
    objective_value: float | None = None
    solution: dict[str, Any] | None = None
    violations: list[ConstraintViolation] = Field(default_factory=list)
    infeasibility_reasons: list[str] = Field(default_factory=list)
    error_message: str | None = None
    solver_metadata: dict[str, Any] = Field(default_factory=dict)


def normalize_scheduling_objective(
    objective: str | None,
) -> Literal["weighted_tardiness", "makespan"]:
    """Map agent/ingestion scheduling objective names to bdoptimizer objective literals."""
    if objective is None:
        return "weighted_tardiness"
    key = objective.strip().lower()
    if key not in SCHEDULING_OBJECTIVE_MAP:
        raise ValueError(
            f"Unsupported scheduling objective '{objective}'. "
            f"Supported: {sorted(SCHEDULING_OBJECTIVE_MAP)}."
        )
    return SCHEDULING_OBJECTIVE_MAP[key]


def _convert_job_weight(job_id: str, weight: float | int | None) -> int:
    if weight is None:
        return 1
    if isinstance(weight, bool):
        raise ValueError(f"Job '{job_id}' weight must be a positive integer, got bool.")
    if isinstance(weight, int):
        if weight <= 0:
            raise ValueError(f"Job '{job_id}' weight must be > 0, got {weight}.")
        return weight
    if isinstance(weight, float):
        if not weight.is_integer():
            raise ValueError(
                f"Job '{job_id}' has fractional weight {weight}; "
                "fractional weights cannot be silently rounded or truncated."
            )
        int_weight = int(weight)
        if int_weight <= 0:
            raise ValueError(f"Job '{job_id}' weight must be > 0, got {weight}.")
        return int_weight
    raise ValueError(f"Job '{job_id}' weight must be an integer, got {weight!r}.")


def scheduling_input_to_engine(
    scheduling_input: SchedulingInput,
    objective_override: str | None = None,
) -> tuple[EngineScheduling, dict[str, tuple[str, str]]]:
    """
    Convert SchedulingInput into bdoptimizer.scheduling.Scheduling without
    silently rounding or discarding scheduling data.

    Returns (engine_scheduling, engine_op_id_to_job_op_pair).
    """
    if scheduling_input.horizon is None or scheduling_input.horizon <= 0:
        raise ValueError("Planning horizon must be a positive integer.")

    horizon = scheduling_input.horizon
    objective = normalize_scheduling_objective(
        objective_override if objective_override is not None else scheduling_input.objective
    )

    engine_machines = tuple(
        EngineMachine(
            id=machine.id,
            outages=tuple(
                EngineWindow(start=o.start, end=o.end)
                for o in sorted(machine.outages, key=lambda w: w.start)
            ),
        )
        for machine in scheduling_input.machines
    )

    op_id_map: dict[str, tuple[str, str]] = {}
    unique_op_lookup: dict[str, list[str]] = {}
    engine_jobs: list[EngineJob] = []

    for job in scheduling_input.jobs:
        if job.due is not None:
            due = job.due
        elif objective == "makespan":
            if job.deadline is not None:
                due = job.deadline
            elif horizon is not None:
                due = horizon
            else:
                raise ValueError(
                    f"Job '{job.id}' is missing due_date, deadline, and horizon."
                )
        else:
            raise ValueError(
                f"Job '{job.id}' is missing due_date, required for objective 'weighted_tardiness'."
            )

        weight = _convert_job_weight(job.id, job.weight)
        release = 0 if job.release is None else job.release
        return_minutes = 0 if job.return_minutes is None else job.return_minutes

        engine_ops: list[EngineOperation] = []
        for op in job.operations:
            namespaced_id = f"{job.id}:{op.id}"
            op_id_map[namespaced_id] = (job.id, op.id)
            unique_op_lookup.setdefault(op.id, []).append(namespaced_id)
            engine_ops.append(
                EngineOperation(
                    id=namespaced_id,
                    choices=tuple(
                        EngineChoice(machine=choice.machine, duration=choice.duration)
                        for choice in op.choices
                    ),
                )
            )

        engine_jobs.append(
            EngineJob(
                id=job.id,
                release=release,
                due=due,
                deadline=job.deadline,
                weight=weight,
                return_minutes=return_minutes,
                operations=tuple(engine_ops),
            )
        )

    engine_frozen: list[EngineAssignment] = []
    for frozen in scheduling_input.frozen:
        if frozen.operation in op_id_map:
            target_op = frozen.operation
        else:
            candidates = unique_op_lookup.get(frozen.operation, [])
            if len(candidates) == 1:
                target_op = candidates[0]
            elif len(candidates) > 1:
                raise ValueError(
                    f"Ambiguous frozen operation '{frozen.operation}'; "
                    "use 'job_id:operation_id' format."
                )
            else:
                raise ValueError(
                    f"Frozen assignment references unknown operation '{frozen.operation}'."
                )
        engine_frozen.append(
            EngineAssignment(
                operation=target_op,
                machine=frozen.machine,
                start=frozen.start,
                end=frozen.end,
            )
        )

    engine_scheduling = EngineScheduling(
        problem_type="scheduling",
        schema_version="1.0",
        horizon=horizon,
        objective=objective,
        machines=engine_machines,
        jobs=tuple(engine_jobs),
        frozen=tuple(engine_frozen),
    )
    return engine_scheduling, op_id_map


def optimization_request_to_engine_problem(
    request: OptimizationRequest,
) -> tuple[Allocation | Inventory | Routing | EngineScheduling, dict[str, tuple[str, str]]]:
    """Translate an OptimizationRequest into a validated bdoptimizer BaseProblem."""
    if request.problem_type == "scheduling":
        scheduling_input = (
            request.input_data
            if isinstance(request.input_data, SchedulingInput)
            else SchedulingInput.model_validate(request.input_data)
        )
        return scheduling_input_to_engine(
            scheduling_input,
            objective_override=request.objective,
        )

    payload = request.as_engine_dict()
    payload.setdefault("problem_type", request.problem_type)
    payload.setdefault("schema_version", "1.0")

    if request.problem_type == "allocation":
        return Allocation.model_validate(payload), {}
    if request.problem_type == "inventory":
        return Inventory.model_validate(payload), {}
    if request.problem_type == "routing":
        return Routing.model_validate(payload), {}
    raise ValueError(f"Unsupported problem type: {request.problem_type}")


def validate_optimization_request(request: OptimizationRequest) -> RequirementsResult:
    """
    Validate an OptimizationRequest payload against the Requirements Agent's
    engine schema definitions and bdoptimizer model constraints.
    """
    payload = request.as_engine_dict()
    if request.objective and "objective" not in payload:
        payload["objective"] = request.objective

    result = check_requirements(
        problem_type=request.problem_type,
        available_data=payload,
    )

    if isinstance(request.input_data, SchedulingInput):
        invalid_fields = list(result.invalid_fields)
        if request.input_data.horizon is None or request.input_data.horizon <= 0:
            invalid_fields.append("horizon must be a positive integer.")
        for job in request.input_data.jobs:
            try:
                _convert_job_weight(job.id, job.weight)
            except ValueError as exc:
                invalid_fields.append(str(exc))
            for op in job.operations:
                if not op.choices:
                    invalid_fields.append(
                        f"Job '{job.id}' operation '{op.id}' has no eligible machine choices."
                    )
        if invalid_fields != result.invalid_fields:
            questions = list(result.clarification_questions)
            questions.extend(
                f"Please correct: {field}"
                for field in invalid_fields
                if field not in result.invalid_fields
            )
            return RequirementsResult(
                problem_type=result.problem_type,
                is_complete=not result.missing_fields and not invalid_fields,
                missing_fields=result.missing_fields,
                invalid_fields=invalid_fields,
                clarification_questions=questions,
                status="invalid_data",
            )

    return result
