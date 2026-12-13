
from collections import defaultdict
from pathlib import Path
from typing import Any

from packages.ingestion.csv_reader import read_csv
from packages.ingestion.models import (
    FrozenAssignment,
    Job,
    Machine,
    MachineChoice,
    Operation,
    Outage,
    SchedulingInput,
)

EXPECTED_COLUMNS = {
    "machines": {"machine_code"},
    "outages": {"machine_code", "downtime_start", "downtime_end"},
    "jobs": {
        "job_id",
        "release_time",
        "due_date",
        "deadline",
        "job_priority",
        "return_duration",
    },
    "operations": {"job_id", "operation_id"},
    "choices": {"job_id", "operation_id", "eligible_machine", "processing_time"},
    "frozen": {
        "job_id",
        "operation_id",
        "machine_code",
        "frozen_start",
        "frozen_end",
    },
}

OBJECTIVE_ALIASES = {
    "makespan": "minimize_makespan",
    "minimize_makespan": "minimize_makespan",
    "weighted_tardiness": "weighted_tardiness",
    "minimize_weighted_tardiness": "weighted_tardiness",
}

SUPPORTED_SCHEDULING_OBJECTIVES = {
    "minimize_makespan",
    "weighted_tardiness",
}


def _validate_expected_columns(
    rows: list[dict[str, Any]],
    table_name: str,
) -> None:
    """Reject unsupported columns so uploaded fields are never silently dropped."""
    allowed = EXPECTED_COLUMNS[table_name]
    for row_number, row in enumerate(rows, start=2):
        if not isinstance(row, dict):
            raise ValueError(
                f"{table_name}.csv row {row_number}: Row must be a dictionary."
            )
        unexpected = set(row.keys()) - allowed
        if unexpected:
            raise ValueError(
                f"{table_name}.csv row {row_number}: "
                f"Unsupported columns {sorted(unexpected)}. "
                f"Supported columns: {sorted(allowed)}."
            )


def _optional_str(row: dict[str, Any], key: str) -> str:
    value = row.get(key)
    return "" if value is None else str(value).strip()


def _parse_int(value: Any, field_name: str, table_name: str, row_number: int) -> int:
    if isinstance(value, bool):
        raise ValueError(
            f"{table_name}.csv row {row_number}: {field_name} must be an integer."
        )
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{table_name}.csv row {row_number}: {field_name} must be an integer."
        ) from exc


def assemble_machines(
    machine_rows: list[dict[str, Any]],
    outage_rows: list[dict[str, Any]]
) -> list[Machine]:
    """
    Combine machines.csv and outages.csv into Machine objects.
    """
    _validate_expected_columns(machine_rows, "machines")
    _validate_expected_columns(outage_rows, "outages")

    machines = {}

    # Read machine records
    for row_number, row in enumerate(machine_rows, start=2):
        machine_id = str(row.get("machine_code", "")).strip()

        if not machine_id:
            raise ValueError(
                f"machines.csv row {row_number}: machine_code is required."
            )

        if machine_id in machines:
            raise ValueError(
                f"Duplicate machine_code found: {machine_id}"
            )

        machines[machine_id] = Machine(id=machine_id)

    # Attach outages to their machines
    for row_number, row in enumerate(outage_rows, start=2):
        machine_id = row.get("machine_code", "").strip()

        if machine_id not in machines:
            raise ValueError(
                f"outages.csv row {row_number}: "
                f"Unknown machine_code '{machine_id}'."
            )

        try:
            start = int(row["downtime_start"])
            end = int(row["downtime_end"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                f"outages.csv row {row_number}: "
                "downtime_start and downtime_end must be integers."
            )

        if start < 0 or end <= start:
            raise ValueError(
                f"outages.csv row {row_number}: "
                "Invalid outage time range."
            )

        machines[machine_id].outages.append(
            Outage(start=start, end=end)
        )

    return list(machines.values())

def assemble_jobs(
    job_rows: list[dict[str, Any]],
    operation_rows: list[dict[str, Any]]
) -> list[Job]:
    """
    Combine jobs.csv and operations.csv into nested Job objects.
    """
    _validate_expected_columns(job_rows, "jobs")
    _validate_expected_columns(operation_rows, "operations")

    jobs = {}

    # Create jobs
    for row_number, row in enumerate(job_rows, start=2):
        job_id = str(row.get("job_id", "")).strip()

        if not job_id:
            raise ValueError(
                f"jobs.csv row {row_number}: job_id is required."
            )

        if job_id in jobs:
            raise ValueError(
                f"Duplicate job_id found: {job_id}"
            )

        try:
            release_raw = _optional_str(row, "release_time")
            due_raw = _optional_str(row, "due_date")
            deadline_raw = _optional_str(row, "deadline")
            weight_raw = _optional_str(row, "job_priority")
            return_raw = _optional_str(row, "return_duration")

            release = int(release_raw) if release_raw else None
            due = int(due_raw) if due_raw else None
            deadline = int(deadline_raw) if deadline_raw else None
            weight = float(weight_raw) if weight_raw else None
            return_minutes = int(return_raw) if return_raw else None
        except ValueError as exc:
            raise ValueError(
                f"jobs.csv row {row_number}: Invalid numeric job value."
            ) from exc

        if release is not None and release < 0:
            raise ValueError(
                f"jobs.csv row {row_number}: release_time cannot be negative."
            )
        if due is not None and due < 0:
            raise ValueError(
                f"jobs.csv row {row_number}: due_date cannot be negative."
            )
        if deadline is not None and deadline < 0:
            raise ValueError(
                f"jobs.csv row {row_number}: deadline cannot be negative."
            )
        if release is not None and deadline is not None and deadline < release:
            raise ValueError(
                f"jobs.csv row {row_number}: deadline cannot be earlier than release_time."
            )
        if weight is not None and weight <= 0:
            raise ValueError(
                f"jobs.csv row {row_number}: job_priority must be greater than zero."
            )
        if return_minutes is not None and return_minutes < 0:
            raise ValueError(
                f"jobs.csv row {row_number}: return_duration cannot be negative."
            )

        jobs[job_id] = Job(
            id=job_id,
            release=release,
            due=due,
            deadline=deadline,
            weight=weight,
            return_minutes=return_minutes,
        )

    # Attach operations to their jobs
    seen_operations = set()

    for row_number, row in enumerate(operation_rows, start=2):
        job_id = row.get("job_id", "").strip()
        operation_id = row.get("operation_id", "").strip()

        if job_id not in jobs:
            raise ValueError(
                f"operations.csv row {row_number}: "
                f"Unknown job_id '{job_id}'."
            )

        if not operation_id:
            raise ValueError(
                f"operations.csv row {row_number}: "
                "operation_id is required."
            )

        operation_key = (job_id, operation_id)

        if operation_key in seen_operations:
            raise ValueError(
                f"Duplicate operation_id '{operation_id}' "
                f"for job '{job_id}'."
            )

        seen_operations.add(operation_key)

        jobs[job_id].operations.append(
            Operation(id=operation_id)
        )

    return list(jobs.values())


def assemble_choices(
    jobs: list[Job],
    machine_rows: list[dict[str, Any]],
    choice_rows: list[dict[str, Any]]
) -> None:
    """
    Attach eligible machine choices to their corresponding operations.
    """
    _validate_expected_columns(choice_rows, "choices")

    # Collect all valid machine IDs
    machine_ids = {
        str(row.get("machine_code", "")).strip()
        for row in machine_rows
    }

    # Create a lookup for jobs and operations
    operation_lookup = {}

    for job in jobs:
        for operation in job.operations:
            operation_key = (job.id, operation.id)
            operation_lookup[operation_key] = operation

    # Attach choices
    for row_number, row in enumerate(choice_rows, start=2):
        job_id = str(row.get("job_id", "")).strip()
        operation_id = str(row.get("operation_id", "")).strip()
        machine_id = str(row.get("eligible_machine", "")).strip()

        if not job_id or not operation_id or not machine_id:
            raise ValueError(
                f"choices.csv row {row_number}: "
                "job_id, operation_id and eligible_machine are required."
            )

        operation_key = (job_id, operation_id)

        if operation_key not in operation_lookup:
            raise ValueError(
                f"choices.csv row {row_number}: "
                f"Unknown operation '{operation_id}' "
                f"for job '{job_id}'."
            )

        if machine_id not in machine_ids:
            raise ValueError(
                f"choices.csv row {row_number}: "
                f"Unknown machine '{machine_id}'."
            )

        try:
            duration = _parse_int(
                row["processing_time"], "processing_time", "choices", row_number
            )
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"choices.csv row {row_number}: "
                "processing_time must be an integer."
            ) from exc

        if duration <= 0:
            raise ValueError(
                f"choices.csv row {row_number}: "
                "processing_time must be greater than zero."
            )

        operation = operation_lookup[operation_key]

        if any(
            choice.machine == machine_id
            for choice in operation.choices
        ):
            raise ValueError(
                f"Duplicate machine choice '{machine_id}' "
                f"for operation '{operation_id}'."
            )

        operation.choices.append(
            MachineChoice(
                machine=machine_id,
                duration=duration
            )
        )


def assemble_frozen(
    jobs: list[Job],
    machines: list[Machine],
    frozen_rows: list[dict[str, Any]],
    horizon: int | None = None,
) -> list[FrozenAssignment]:
    """
    Validate and assemble frozen.csv rows into FrozenAssignment objects.

    Note: The current FrozenAssignment model exposes a single `operation` string
    without a separate `job_id` field, while Operation.id is scoped per job.
    To avoid discarding job identity until the optimization engine interface is
    finalized, `operation` is encoded consistently as `f"{job_id}:{operation_id}"`.
    """
    _validate_expected_columns(frozen_rows, "frozen")

    machine_lookup = {machine.id: machine for machine in machines}
    job_lookup = {job.id: job for job in jobs}
    operation_lookup = {
        (job.id, operation.id): operation
        for job in jobs
        for operation in job.operations
    }

    frozen_assignments: list[FrozenAssignment] = []
    seen_operations: set[tuple[str, str]] = set()
    machine_intervals: dict[str, list[tuple[int, int]]] = defaultdict(list)

    for row_number, row in enumerate(frozen_rows, start=2):
        job_id = str(row.get("job_id", "")).strip()
        operation_id = str(row.get("operation_id", "")).strip()
        machine_id = str(row.get("machine_code", "")).strip()

        if not job_id or not operation_id or not machine_id:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                "job_id, operation_id and machine_code are required."
            )

        operation_key = (job_id, operation_id)
        if operation_key not in operation_lookup:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Unknown operation '{operation_id}' for job '{job_id}'."
            )

        if machine_id not in machine_lookup:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Unknown machine_code '{machine_id}'."
            )

        if operation_key in seen_operations:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Duplicate frozen assignment for job '{job_id}', "
                f"operation '{operation_id}'."
            )
        seen_operations.add(operation_key)

        if "frozen_start" not in row or "frozen_end" not in row:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                "frozen_start and frozen_end must be integers."
            )

        start = _parse_int(row["frozen_start"], "frozen_start", "frozen", row_number)
        end = _parse_int(row["frozen_end"], "frozen_end", "frozen", row_number)

        if start < 0 or end <= start:
            raise ValueError(
                f"frozen.csv row {row_number}: Invalid frozen time range."
            )

        if horizon is not None and end > horizon:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Frozen end {end} exceeds planning horizon {horizon}."
            )

        job = job_lookup[job_id]
        if job.release is not None and start < job.release:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Frozen start {start} is earlier than job release {job.release}."
            )

        if job.deadline is not None and end > job.deadline:
            raise ValueError(
                f"frozen.csv row {row_number}: "
                f"Frozen end {end} exceeds job deadline {job.deadline}."
            )

        operation = operation_lookup[operation_key]
        if operation.choices:
            matching_choice = next(
                (choice for choice in operation.choices if choice.machine == machine_id),
                None,
            )
            if matching_choice is None:
                raise ValueError(
                    f"frozen.csv row {row_number}: "
                    f"Machine '{machine_id}' is not an eligible choice for "
                    f"job '{job_id}', operation '{operation_id}'."
                )
            if (end - start) != matching_choice.duration:
                raise ValueError(
                    f"frozen.csv row {row_number}: "
                    f"Frozen duration {end - start} does not match eligible "
                    f"processing_time {matching_choice.duration} on machine '{machine_id}'."
                )

        machine = machine_lookup[machine_id]
        for outage in machine.outages:
            if start < outage.end and outage.start < end:
                raise ValueError(
                    f"frozen.csv row {row_number}: "
                    f"Frozen interval [{start}, {end}) overlaps outage "
                    f"[{outage.start}, {outage.end}) on machine '{machine_id}'."
                )

        for prev_start, prev_end in machine_intervals[machine_id]:
            if start < prev_end and prev_start < end:
                raise ValueError(
                    f"frozen.csv row {row_number}: "
                    f"Frozen interval [{start}, {end}) overlaps existing frozen "
                    f"assignment [{prev_start}, {prev_end}) on machine '{machine_id}'."
                )

        machine_intervals[machine_id].append((start, end))
        frozen_assignments.append(
            FrozenAssignment(
                operation=f"{job_id}:{operation_id}",
                machine=machine_id,
                start=start,
                end=end,
            )
        )

    return frozen_assignments


def normalize_scheduling_objective(objective: str | None) -> str | None:
    """Validate and normalize scheduling objective metadata."""
    if objective is None:
        return None
    if not isinstance(objective, str) or not objective.strip():
        raise ValueError("Scheduling objective must be a non-empty string when provided.")

    normalized = OBJECTIVE_ALIASES.get(objective.strip().lower(), objective.strip().lower())
    if normalized not in SUPPORTED_SCHEDULING_OBJECTIVES:
        raise ValueError(
            f"Unsupported scheduling objective '{objective}'. "
            f"Supported objectives: {sorted(SUPPORTED_SCHEDULING_OBJECTIVES)}."
        )
    return normalized


def assemble_scheduling_input(
    machine_rows: list[dict[str, Any]],
    job_rows: list[dict[str, Any]],
    operation_rows: list[dict[str, Any]],
    choice_rows: list[dict[str, Any]],
    horizon: int | str,
    objective: str | None = None,
    outage_rows: list[dict[str, Any]] | None = None,
    frozen_rows: list[dict[str, Any]] | None = None,
) -> SchedulingInput:
    """
    Assemble multi-table scheduling CSV records and metadata into SchedulingInput.
    """
    if horizon is None or isinstance(horizon, bool):
        raise ValueError("Planning horizon is required and must be a positive integer.")
    try:
        parsed_horizon = int(horizon)
    except (TypeError, ValueError) as exc:
        raise ValueError("Planning horizon must be a positive integer.") from exc

    if parsed_horizon <= 0:
        raise ValueError("Planning horizon must be greater than zero.")

    normalized_objective = normalize_scheduling_objective(objective)

    if not machine_rows:
        raise ValueError("machines.csv cannot be empty.")
    if not job_rows:
        raise ValueError("jobs.csv cannot be empty.")
    if not operation_rows:
        raise ValueError("operations.csv cannot be empty.")
    if not choice_rows:
        raise ValueError("choices.csv cannot be empty.")

    machines = assemble_machines(machine_rows, outage_rows or [])
    jobs = assemble_jobs(job_rows, operation_rows)
    assemble_choices(jobs, machine_rows, choice_rows)

    for job in jobs:
        if not job.operations:
            raise ValueError(f"Job '{job.id}' must have at least one operation.")
        if job.release is not None and job.release >= parsed_horizon:
            raise ValueError(
                f"Job '{job.id}' release time {job.release} must be less than horizon {parsed_horizon}."
            )
        if normalized_objective == "weighted_tardiness" and job.due is None:
            raise ValueError(
                f"Job '{job.id}' is missing due_date, which is required for objective 'weighted_tardiness'."
            )
        for operation in job.operations:
            if not operation.choices:
                raise ValueError(
                    f"Operation '{operation.id}' of job '{job.id}' must have at least one machine choice."
                )

    frozen = assemble_frozen(
        jobs=jobs,
        machines=machines,
        frozen_rows=frozen_rows or [],
        horizon=parsed_horizon,
    )

    return SchedulingInput(
        problem_type="scheduling",
        horizon=parsed_horizon,
        objective=normalized_objective,
        machines=machines,
        jobs=jobs,
        frozen=frozen,
    )


def assemble_scheduling_from_csv_paths(
    file_paths: dict[str, str | Path],
    horizon: int | str,
    objective: str | None = None,
) -> SchedulingInput:
    """
    Read multiple scheduling CSV files by role name and assemble SchedulingInput.

    Required keys in `file_paths`: machines, jobs, operations, choices.
    Optional keys in `file_paths`: outages, frozen.
    """
    required_tables = ("machines", "jobs", "operations", "choices")
    missing_tables = [table for table in required_tables if table not in file_paths]
    if missing_tables:
        raise ValueError(
            f"Missing required scheduling CSV files: {missing_tables}."
        )

    allowed_tables = set(EXPECTED_COLUMNS.keys())
    unknown_tables = set(file_paths.keys()) - allowed_tables
    if unknown_tables:
        raise ValueError(
            f"Unsupported scheduling CSV table keys: {sorted(unknown_tables)}."
        )

    import csv as _csv

    for table_name, file_path in file_paths.items():
        path = Path(file_path)
        if path.exists() and path.is_file() and path.suffix.lower() == ".csv":
            with path.open(mode="r", encoding="utf-8-sig", newline="") as handle:
                header_row = next(_csv.reader(handle), None)
                if header_row:
                    unexpected = {h.strip() for h in header_row} - EXPECTED_COLUMNS[table_name]
                    if unexpected:
                        raise ValueError(
                            f"{table_name}.csv: Unsupported columns {sorted(unexpected)}. "
                            f"Supported columns: {sorted(EXPECTED_COLUMNS[table_name])}."
                        )

    machine_rows = read_csv(file_paths["machines"])
    job_rows = read_csv(file_paths["jobs"])
    operation_rows = read_csv(file_paths["operations"])
    choice_rows = read_csv(file_paths["choices"])
    outage_rows = read_csv(file_paths["outages"]) if "outages" in file_paths else []
    frozen_rows = read_csv(file_paths["frozen"]) if "frozen" in file_paths else []

    return assemble_scheduling_input(
        machine_rows=machine_rows,
        job_rows=job_rows,
        operation_rows=operation_rows,
        choice_rows=choice_rows,
        horizon=horizon,
        objective=objective,
        outage_rows=outage_rows,
        frozen_rows=frozen_rows,
    )


def assemble_scheduling_from_directory(
    directory: str | Path,
    horizon: int | str,
    objective: str | None = None,
) -> SchedulingInput:
    """
    Load standard scheduling CSV files from a directory and assemble SchedulingInput.
    """
    base = Path(directory)
    if not base.exists() or not base.is_dir():
        raise FileNotFoundError(f"Scheduling dataset directory not found: {base}")

    file_paths: dict[str, str | Path] = {
        "machines": base / "machines.csv",
        "jobs": base / "jobs.csv",
        "operations": base / "operations.csv",
        "choices": base / "choices.csv",
    }

    for optional_name in ("outages", "frozen"):
        candidate = base / f"{optional_name}.csv"
        if candidate.exists():
            file_paths[optional_name] = candidate

    return assemble_scheduling_from_csv_paths(
        file_paths=file_paths,
        horizon=horizon,
        objective=objective,
    )