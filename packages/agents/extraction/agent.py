
import json

from packages.integrations.featherless.client import generate_response
from packages.agents.extraction.models import RuleExtractionResult


# Constraints supported by Member 1's optimization engine
SUPPORTED_CONSTRAINTS = {
    "allocation": [
        "supply_capacity",
        "demand_fulfillment",
        "transportation_eligibility",
        "lane_capacity",
        "shared_resource_capacity",
        "resource_consumption",
        "budget_limitation",
        "shortage_penalty"
    ],

    "inventory": [
        "initial_inventory",
        "supplier_lead_time",
        "inventory_demand",
        "scheduled_receipts",
        "maximum_order_quantity",
        "safety_stock",
        "storage_capacity"
    ],

    "scheduling": [
        "machine_eligibility",
        "processing_duration",
        "operation_precedence",
        "machine_maintenance",
        "job_availability",
        "contractual_deadline",
        "preferred_completion_time",
        "job_priority",
        "frozen_assignment"
    ],

    "routing": [
        "vehicle_capacity",
        "vehicle_availability",
        "depot_return_deadline",
        "delivery_quantity",
        "earliest_service_time",
        "latest_service_time",
        "service_duration",
        "travel_time"
    ]
}


SYSTEM_PROMPT = """
You are the Rule Extraction Agent of BDOptimizer.

Your job is to identify business restrictions from user instructions.

BDOptimizer supports four optimization problem types:

1. allocation
2. inventory
3. scheduling
4. routing

Extract only constraints supported by the supplied optimization engine.

Rules:

- Identify hard constraints and soft preferences.
- Extract exact values when provided.
- Never invent missing values or entity IDs.
- Preserve the user's original instruction in source_text.
- Ask questions when important information is missing.
- Put unsupported requirements in unsupported_rules.
- Do not generate mathematical equations or solver code.
- Do not approve business rules.
- Do not create constraints that the engine does not support.

Important:

- A scheduling due time is a soft preference under weighted_tardiness.
- A scheduling contractual deadline is a hard constraint.
- Scheduling job priority is represented by weight.
- Allocation shortage penalties are represented by shortage_penalty_minor.
- Routing only supports minimizing travel_minutes.
- Refrigerated-vehicle compatibility and weighted urgent-delivery
  priorities are NOT supported by the current routing schema.
- Machine non-overlap and other automatically enforced rules
  should not be added as extra specification fields.

Only return JSON.

Required JSON structure:

{
    "problem_type": "",
    "rules": [
        {
            "problem_type": "",
            "constraint_type": "",
            "severity": "hard",
            "parameters": {},
            "source_text": "",
            "status": "proposed",
            "clarification": null
        }
    ],
    "clarification_questions": [],
    "unsupported_rules": []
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


def extract_business_rules(
    user_request: str,
    problem_type: str,
    *,
    org_id: str | None = None,
    persist_records: bool = False,
):

    if not user_request.strip():
        raise ValueError("Business request cannot be empty.")

    if problem_type not in SUPPORTED_CONSTRAINTS:
        raise ValueError(f"Unsupported problem type: {problem_type}")

    prompt_data = {
        "problem_type": problem_type,
        "supported_constraints": SUPPORTED_CONSTRAINTS[problem_type],
        "user_request": user_request
    }

    response = generate_response(
        SYSTEM_PROMPT,
        json.dumps(prompt_data),
        json_mode=True,
        org_id=org_id,
        persist_records=persist_records,
    )

    result = RuleExtractionResult.model_validate_json(_strip_json_fences(response))

    if result.problem_type != problem_type:
        raise ValueError("AI returned an incorrect problem type.")

    for rule in result.rules:
        if rule.problem_type != problem_type:
            raise ValueError("Rule has an incorrect problem type.")

        if rule.constraint_type not in SUPPORTED_CONSTRAINTS[problem_type]:
            raise ValueError(
                f"Unsupported constraint returned: {rule.constraint_type}"
            )

    return result


# Test the Rule Extraction Agent
if __name__ == "__main__":

    request = (
        "Vehicle V1 must not carry more than "
        "100 units and must return to the depot "
        "by minute 480."
    )

    result = extract_business_rules(
        request,
        "routing"
    )

    print("\nBDOptimizer - Rule Extraction")
    print(result.model_dump_json(indent=2))
