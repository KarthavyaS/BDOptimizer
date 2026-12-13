
import json

from packages.integrations.featherless.client import generate_response
from packages.agents.mapping.models import DataMappingResult


# Fields supported by Member 1's optimization engine
SUPPORTED_FIELDS = {
    "allocation": [
        "currency",
        "budget_minor",
        "supplies[].id",
        "supplies[].product",
        "supplies[].units",
        "demands[].id",
        "demands[].product",
        "demands[].units",
        "demands[].shortage_penalty_minor",
        "lanes[].id",
        "lanes[].source",
        "lanes[].demand",
        "lanes[].unit_cost_minor",
        "lanes[].capacity",
        "pools[].id",
        "pools[].capacity"
    ],

    "inventory": [
        "currency",
        "storage_capacity",
        "items[].id",
        "items[].initial",
        "items[].lead_periods",
        "items[].periods[].demand",
        "items[].periods[].receipts",
        "items[].periods[].max_order",
        "items[].periods[].unit_cost_minor",
        "items[].periods[].setup_cost_minor",
        "items[].periods[].holding_cost_minor",
        "items[].periods[].safety_stock"
    ],

    "routing": [
        "vehicles[].id",
        "vehicles[].capacity",
        "vehicles[].available",
        "vehicles[].return_by",
        "stops[].id",
        "stops[].units",
        "stops[].earliest",
        "stops[].latest",
        "stops[].service",
        "travel_minutes"
    ],

    "scheduling": [
        "horizon",
        "objective",
        "machines[].id",
        "machines[].outages[].start",
        "machines[].outages[].end",
        "jobs[].id",
        "jobs[].release",
        "jobs[].due",
        "jobs[].deadline",
        "jobs[].weight",
        "jobs[].return_minutes",
        "jobs[].operations[].id",
        "jobs[].operations[].choices[].machine",
        "jobs[].operations[].choices[].duration",
        "frozen[].operation",
        "frozen[].machine",
        "frozen[].start",
        "frozen[].end"
    ]
}


SYSTEM_PROMPT = """
You are the Data Mapping Agent of BDOptimizer.

Your job is to understand unfamiliar business column names
and map them to the correct fields in the optimization schema.

BDOptimizer supports four problem types:

1. allocation
2. inventory
3. routing
4. scheduling

You will receive:
- Problem type
- Source column names
- Optional sample rows
- Allowed target fields

Your responsibilities:

1. Understand what each source column represents.
2. Suggest the correct target field.
3. Provide a confidence score between 0 and 1.
4. Explain why the mapping is suitable.
5. Ask questions when a mapping is ambiguous.

IMPORTANT RULES:

- Use ONLY the supplied allowed target fields.
- Never invent column names.
- Never invent missing information.
- Do not modify the original column names.
- Do not invent data values.
- Every source column must have at least one mapping.
- If a column cannot be mapped, use "UNSUPPORTED"
  and set its status to "unsupported".
- Low-confidence mappings must use "needs_confirmation".
- Never automatically approve an uncertain mapping.
- Consider sample values when provided.

CONFIDENCE RULES:

- Confidence >= 0.80: status can be "proposed".
- Confidence < 0.80: status must be "needs_confirmation".
- Unsupported mappings must use confidence 0.0
  and status "unsupported".

SPECIAL ALLOCATION MAPPING RULES:

For allocation problems:

- source_warehouse_id can map to both
  supplies[].id and lanes[].source.

- product_name can map to both
  supplies[].product and demands[].product.

- available_units maps to supplies[].units.

- destination_store_id can map to both
  demands[].id and lanes[].demand.

- requested_units maps to demands[].units.

- shipping_cost_minor maps to lanes[].unit_cost_minor.

A source column may have multiple mapping entries
when the business schema requires it.

IMPORTANT:
- lanes[].id must be a unique lane identifier.
- Never map product names to lanes[].id.
- If a lane identifier is unavailable, ask for clarification.
- Never invent a lane identifier.

Return a mapping entry for EVERY source column.
A source column may appear multiple times when required.

Return only complete, valid JSON.

Use exactly this structure:

{
    "problem_type": "",
    "mappings": [
        {
            "source_column": "",
            "suggested_field": "",
            "problem_type": "",
            "confidence": 0.0,
            "explanation": "",
            "status": "proposed"
        }
    ],
    "clarification_questions": []
}
"""


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def map_business_columns(
    columns: list[str],
    problem_type: str,
    sample_rows: list[dict] | None = None
):

    # Validate problem type
    if problem_type not in SUPPORTED_FIELDS:
        raise ValueError(
            f"Unsupported problem type: {problem_type}"
        )

    # Validate source columns
    if not columns:
        raise ValueError("At least one column is required.")

    if not all(
        isinstance(column, str) and column.strip()
        for column in columns
    ):
        raise ValueError(
            "Column names must be non-empty strings."
        )

    if len(columns) != len(set(columns)):
        raise ValueError(
            "Duplicate source column names are not allowed."
        )

    # Validate sample rows
    if sample_rows is not None:
        if not isinstance(sample_rows, list):
            raise ValueError("Sample rows must be a list.")

        if not all(isinstance(row, dict) for row in sample_rows):
            raise ValueError("Every sample row must be a dictionary.")

    # Prepare information for the AI
    input_data = {
        "problem_type": problem_type,
        "source_columns": columns,
        "sample_rows": sample_rows or [],
        "allowed_target_fields": SUPPORTED_FIELDS[problem_type]
    }

    response = generate_response(
        SYSTEM_PROMPT,
        json.dumps(input_data),
        json_mode=True
    )

    print("\n========== LLM DEBUG ==========")
    print("Response length:", len(response))
    print("Raw response:")
    print(response)
    print("================================\n")

    # Validate AI response structure
    result = DataMappingResult.model_validate_json(_strip_json_fences(response))

    if result.problem_type != problem_type:
        raise ValueError(
            "AI returned an incorrect problem type."
        )

    # Validate individual mappings
    seen_mappings = set()

    for mapping in result.mappings:

        if mapping.problem_type != problem_type:
            raise ValueError(
                "Incorrect problem type in mapping."
            )

        if mapping.source_column not in columns:
            raise ValueError(
                f"Unknown source column: {mapping.source_column}"
            )

        # Prevent duplicate source-target pairs
        mapping_key = (
            mapping.source_column,
            mapping.suggested_field
        )

        if mapping_key in seen_mappings:
            raise ValueError(
                f"Duplicate mapping detected: {mapping_key}"
            )

        seen_mappings.add(mapping_key)

        # Validate unsupported mappings
        if mapping.status == "unsupported":

            if mapping.suggested_field != "UNSUPPORTED":
                raise ValueError(
                    "Unsupported mappings must use the UNSUPPORTED field."
                )

            if mapping.confidence != 0:
                raise ValueError(
                    "Unsupported mappings must have confidence 0."
                )

        else:

            # Validate target field
            if mapping.suggested_field not in SUPPORTED_FIELDS[problem_type]:
                raise ValueError(
                    f"Unsupported target field: {mapping.suggested_field}"
                )

            # Validate confidence and status consistency
            if mapping.confidence < 0.80:

                if mapping.status != "needs_confirmation":
                    raise ValueError(
                        f"Low-confidence mapping for "
                        f"'{mapping.source_column}' requires confirmation."
                    )

            elif mapping.status != "proposed":
                raise ValueError(
                    f"High-confidence mapping for "
                    f"'{mapping.source_column}' should be proposed."
                )

    # Check whether every source column has been mapped
    mapped_columns = {
        mapping.source_column
        for mapping in result.mappings
    }

    missing_columns = set(columns) - mapped_columns

    if missing_columns:
        raise ValueError(
            f"Missing mappings for source columns: "
            f"{sorted(missing_columns)}"
        )

    return result


# Test the Data Mapping Agent
if __name__ == "__main__":

    sample_columns = [
        "planning_horizon",
        "optimization_objective",
        "machine_code",
        "downtime_start",
        "downtime_end",
        "job_id",
        "release_time",
        "due_date",
        "deadline",
        "job_priority",
        "return_duration",
        "operation_id",
        "eligible_machine",
        "processing_time",
        "frozen_operation_id",
        "frozen_machine",
        "frozen_start",
        "frozen_end"
    ]

    sample_rows = [{
        "planning_horizon": 100,
        "optimization_objective": "minimize_makespan",
        "machine_code": "M-01",
        "downtime_start": 20,
        "downtime_end": 30,
        "job_id": "JOB-001",
        "release_time": 0,
        "due_date": 60,
        "deadline": 80,
        "job_priority": 5,
        "return_duration": 10,
        "operation_id": "OP-001",
        "eligible_machine": "M-01",
        "processing_time": 15,
        "frozen_operation_id": "OP-001",
        "frozen_machine": "M-01",
        "frozen_start": 10,
        "frozen_end": 25
    }]

    result = map_business_columns(
        columns=sample_columns,
        problem_type="scheduling",
        sample_rows=sample_rows
    )

    print("\nBDOptimizer - Data Mapping")
    print(result.model_dump_json(indent=2))
