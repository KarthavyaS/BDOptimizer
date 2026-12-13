import csv
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from packages.agents.mapping.agent import map_business_columns
from packages.agents.mapping.models import ColumnMapping, DataMappingResult
from packages.ingestion.assembler import assemble_scheduling_input
from packages.ingestion.csv_reader import read_csv
from packages.ingestion.models import SchedulingInput


# Maps canonical schema target fields (from Mapping Agent) to scheduling CSV column names
SCHEDULING_TARGET_TO_CSV_COLUMN: dict[str, dict[str, str]] = {
    "machines": {
        "machines[].id": "machine_code",
    },
    "outages": {
        "machines[].id": "machine_code",
        "machines[].outages[].start": "downtime_start",
        "machines[].outages[].end": "downtime_end",
    },
    "jobs": {
        "jobs[].id": "job_id",
        "jobs[].release": "release_time",
        "jobs[].due": "due_date",
        "jobs[].deadline": "deadline",
        "jobs[].weight": "job_priority",
        "jobs[].return_minutes": "return_duration",
    },
    "operations": {
        "jobs[].id": "job_id",
        "jobs[].operations[].id": "operation_id",
    },
    "choices": {
        "jobs[].id": "job_id",
        "jobs[].operations[].id": "operation_id",
        "jobs[].operations[].choices[].machine": "eligible_machine",
        "jobs[].operations[].choices[].duration": "processing_time",
    },
    "frozen": {
        "jobs[].id": "job_id",
        "jobs[].operations[].id": "operation_id",
        "frozen[].operation": "operation_id",
        "frozen[].machine": "machine_code",
        "machines[].id": "machine_code",
        "frozen[].start": "frozen_start",
        "frozen[].end": "frozen_end",
    },
}


class MappingIssue(BaseModel):
    table: str
    source_column: str
    suggested_field: str
    status: Literal["needs_confirmation", "unsupported", "incompatible_target"]
    explanation: str


class MappedCSVBundle(BaseModel):
    problem_type: Literal["allocation", "inventory", "routing", "scheduling"]
    table_mappings: dict[str, DataMappingResult] = Field(default_factory=dict)
    normalized_tables: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    issues: list[MappingIssue] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    scheduling_input: SchedulingInput | None = None
    status: Literal["ready", "needs_confirmation", "unsupported_columns"]


def _read_csv_headers(path: Path) -> list[str]:
    with path.open(mode="r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        headers = next(reader, None)
        if not headers:
            raise ValueError("CSV file must contain headers.")
        return [header.strip() for header in headers]


def _translate_table_rows(
    table_name: str,
    rows: list[dict[str, Any]],
    mappings: list[ColumnMapping],
    allow_needs_confirmation: bool,
) -> tuple[list[dict[str, Any]], list[MappingIssue]]:
    """
    Translate raw CSV rows into standard assembler columns using Mapping Agent output.
    """
    table_target_map = SCHEDULING_TARGET_TO_CSV_COLUMN.get(table_name, {})
    issues: list[MappingIssue] = []
    source_to_target_columns: dict[str, list[str]] = {}
    used_targets: set[str] = set()

    for mapping in mappings:
        if mapping.status == "unsupported":
            issues.append(
                MappingIssue(
                    table=table_name,
                    source_column=mapping.source_column,
                    suggested_field=mapping.suggested_field,
                    status="unsupported",
                    explanation=mapping.explanation,
                )
            )
            continue

        if mapping.status == "needs_confirmation" and not allow_needs_confirmation:
            issues.append(
                MappingIssue(
                    table=table_name,
                    source_column=mapping.source_column,
                    suggested_field=mapping.suggested_field,
                    status="needs_confirmation",
                    explanation=mapping.explanation,
                )
            )
            continue

        if table_target_map:
            if mapping.suggested_field not in table_target_map:
                issues.append(
                    MappingIssue(
                        table=table_name,
                        source_column=mapping.source_column,
                        suggested_field=mapping.suggested_field,
                        status="incompatible_target",
                        explanation=(
                            f"Target field '{mapping.suggested_field}' is not valid "
                            f"for scheduling table '{table_name}'."
                        ),
                    )
                )
                continue

            canonical_col = table_target_map[mapping.suggested_field]
            if canonical_col in used_targets and canonical_col not in source_to_target_columns.get(mapping.source_column, []):
                issues.append(
                    MappingIssue(
                        table=table_name,
                        source_column=mapping.source_column,
                        suggested_field=mapping.suggested_field,
                        status="incompatible_target",
                        explanation=(
                            f"Multiple source columns mapped to '{canonical_col}' "
                            f"in table '{table_name}'."
                        ),
                    )
                )
                continue

            used_targets.add(canonical_col)
            source_to_target_columns.setdefault(mapping.source_column, []).append(canonical_col)
        else:
            source_to_target_columns.setdefault(mapping.source_column, []).append(mapping.suggested_field)

    if issues:
        return [], issues

    all_target_cols = {
        target
        for targets in source_to_target_columns.values()
        for target in targets
    }
    translated_rows: list[dict[str, Any]] = []
    for row in rows:
        translated_row: dict[str, Any] = {}
        for source_col, target_cols in source_to_target_columns.items():
            value = row.get(source_col, "")
            for target_col in target_cols:
                # Handle combined job_id:operation_id in frozen[].operation if job_id wasn't separate
                if (
                    table_name == "frozen"
                    and target_col == "operation_id"
                    and "job_id" not in all_target_cols
                    and isinstance(value, str)
                    and ":" in value
                ):
                    parsed_job, parsed_op = value.split(":", 1)
                    translated_row["job_id"] = parsed_job.strip()
                    translated_row["operation_id"] = parsed_op.strip()
                else:
                    translated_row[target_col] = value
        translated_rows.append(translated_row)

    return translated_rows, []


def map_and_ingest_csvs(
    csv_files: dict[str, str | Path],
    problem_type: Literal["allocation", "inventory", "routing", "scheduling"],
    horizon: int | None = None,
    objective: str | None = None,
    confirmed_mappings: dict[str, DataMappingResult] | None = None,
    allow_needs_confirmation: bool = False,
) -> MappedCSVBundle:
    """
    Read multiple CSV files, map business columns via the Mapping Agent,
    and assemble validated optimization input (SchedulingInput for scheduling).
    """
    if not csv_files:
        raise ValueError("At least one CSV file must be provided.")

    confirmed_mappings = confirmed_mappings or {}
    table_mappings: dict[str, DataMappingResult] = {}
    normalized_tables: dict[str, list[dict[str, Any]]] = {}
    all_issues: list[MappingIssue] = []
    questions: list[str] = []

    for table_name, file_path in csv_files.items():
        path = Path(file_path)
        rows = read_csv(path)
        headers = list(rows[0].keys()) if rows else _read_csv_headers(path)

        if table_name in confirmed_mappings:
            mapping_result = confirmed_mappings[table_name]
        else:
            mapping_result = map_business_columns(
                columns=headers,
                problem_type=problem_type,
                sample_rows=rows[:3],
            )

        table_mappings[table_name] = mapping_result
        questions.extend(mapping_result.clarification_questions)

        translated_rows, table_issues = _translate_table_rows(
            table_name=table_name,
            rows=rows,
            mappings=mapping_result.mappings,
            allow_needs_confirmation=allow_needs_confirmation,
        )
        all_issues.extend(table_issues)
        if not table_issues:
            normalized_tables[table_name] = translated_rows

    if any(issue.status in ("unsupported", "incompatible_target") for issue in all_issues):
        return MappedCSVBundle(
            problem_type=problem_type,
            table_mappings=table_mappings,
            normalized_tables=normalized_tables,
            issues=all_issues,
            clarification_questions=list(dict.fromkeys(questions)),
            scheduling_input=None,
            status="unsupported_columns",
        )

    if all_issues:
        return MappedCSVBundle(
            problem_type=problem_type,
            table_mappings=table_mappings,
            normalized_tables=normalized_tables,
            issues=all_issues,
            clarification_questions=list(dict.fromkeys(questions)),
            scheduling_input=None,
            status="needs_confirmation",
        )

    scheduling_input: SchedulingInput | None = None
    if problem_type == "scheduling":
        if horizon is None:
            raise ValueError("Planning horizon is required to assemble scheduling input.")
        scheduling_input = assemble_scheduling_input(
            machine_rows=normalized_tables.get("machines", []),
            outage_rows=normalized_tables.get("outages", []),
            job_rows=normalized_tables.get("jobs", []),
            operation_rows=normalized_tables.get("operations", []),
            choice_rows=normalized_tables.get("choices", []),
            frozen_rows=normalized_tables.get("frozen", []),
            horizon=horizon,
            objective=objective,
        )

    return MappedCSVBundle(
        problem_type=problem_type,
        table_mappings=table_mappings,
        normalized_tables=normalized_tables,
        issues=[],
        clarification_questions=list(dict.fromkeys(questions)),
        scheduling_input=scheduling_input,
        status="ready",
    )
