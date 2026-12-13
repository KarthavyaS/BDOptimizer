
import json
from typing import Any

from packages.agents.analyst.models import BusinessAnalysis, ResultInterpretation
from packages.integrations.featherless.client import generate_response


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


# Instructions given to the AI
SYSTEM_PROMPT = """
You are the Business Analyst Agent of BDOptimizer.

BDOptimizer is a general-purpose business decision
optimization platform.

Its MVP supports three business domains:

1. Retail
2. Logistics
3. Manufacturing

The optimization engine supports exactly four problem types:

1. allocation
   Resource allocation, stock transfers and distribution.

2. inventory
   Inventory replenishment and procurement.

3. routing
   Vehicle routing and delivery planning.

4. scheduling
   Production and resource scheduling.

IMPORTANT DOMAIN MAPPING:

Retail:
- Stock transfer between stores -> allocation
- Distribution of products -> allocation
- Inventory replenishment -> inventory
- Procurement planning -> inventory

Logistics:
- Vehicle routing and delivery planning -> routing
- Delivery resource allocation without route planning -> allocation

Manufacturing:
- Production scheduling -> scheduling
- Machine and resource scheduling -> scheduling

Your job is to understand the user's business request.

Identify:

- Business domain.
- Optimization problem type.
- Decision type.
- Short explanation of the request.
- Optimization objective (if stated or clearly implied, otherwise null).
- Business data required by the optimization engine.
- Missing or ambiguous information that needs clarification.

Do not invent business information.
Do not invent missing values.
Do not generate mathematical solver code.
Do not solve the optimization problem yourself.
Do not create unsupported problem types.

Use only these exact values:

business_domain:
retail, logistics, manufacturing, unknown

problem_type:
allocation, inventory, routing, scheduling, unknown

If the request is unclear, use unknown, set is_ambiguous to true,
and ask a clarification question.

Keep your response concise.
Use a maximum of 6 required data items.
Use a maximum of 3 clarification questions.

Return only complete, valid JSON.
Do not include markdown formatting.

Use exactly these JSON fields:

{
    "business_domain": "",
    "problem_type": "",
    "decision_type": "",
    "summary": "",
    "objective": null,
    "required_data": [],
    "missing_information": [],
    "clarification_questions": [],
    "is_ambiguous": false
}
"""


def analyze_business_request(
    user_request: str,
    *,
    org_id: str | None = None,
    persist_records: bool = False,
) -> BusinessAnalysis:

    if not user_request.strip():
        raise ValueError("Business request cannot be empty.")

    response = generate_response(
        SYSTEM_PROMPT,
        user_request,
        json_mode=True,
        org_id=org_id,
        persist_records=persist_records,
    )

    result = BusinessAnalysis.model_validate_json(_strip_json_fences(response))
    if result.problem_type == "unknown":
        result.is_ambiguous = True

    return result


INTERPRETATION_SYSTEM_PROMPT = """
You are the Result Interpretation Agent of BDOptimizer.

Your job is to translate verified optimization engine diagnostics and outputs
into a clear, business-friendly explanation.

STRICT RULES:
- Use ONLY the provided optimization response and deterministic diagnostics.
- NEVER invent numbers, assignments, routes, quantities, or objective values.
- NEVER claim a feasible or optimal solution was found if solver_status is
  not 'optimal' or 'feasible'.
- Highlight any reported infeasibility reasons or constraint violations accurately.

Return only complete, valid JSON matching this schema:
{
    "problem_type": "",
    "execution_status": "",
    "executive_summary": "",
    "key_decisions": [],
    "constraint_and_feasibility_notes": [],
    "warnings": [],
    "recommended_next_steps": []
}
"""


def interpret_optimization_result(
    response: Any,
    diagnostics: Any,
    use_llm: bool = True,
) -> ResultInterpretation:
    """
    Interpret verified optimizer output and diagnostics into business language.
    Never fabricates solutions when the engine did not solve or is unimplemented.
    """
    if response.status == "not_implemented":
        return ResultInterpretation(
            problem_type=response.problem_type,
            execution_status="not_implemented",
            executive_summary=(
                "The optimization request was validated and prepared, but no "
                "solution was generated because the optimization engine solver "
                "is not yet implemented."
            ),
            key_decisions=[],
            constraint_and_feasibility_notes=list(diagnostics.summary_points),
            warnings=[response.error_message] if response.error_message else [],
            recommended_next_steps=[
                "Pass BDOptimizerEngineAdapter or another OptimizationEngine implementation to coordinate_optimization_workflow and re-run."
            ],
        )

    if not use_llm or response.status in ("invalid_input", "error"):
        notes = list(diagnostics.summary_points)
        for violation in diagnostics.violations:
            notes.append(f"[{violation.constraint_type}] {violation.message}")
        for reason in diagnostics.infeasibility_reasons:
            notes.append(f"Infeasibility: {reason}")

        if diagnostics.has_solution:
            summary = (
                f"Optimization completed with status '{response.status}'"
                + (
                    f" (objective {diagnostics.objective_name}={diagnostics.objective_value})."
                    if diagnostics.objective_value is not None
                    else "."
                )
            )
            decisions = list(diagnostics.summary_points)
            next_steps = ["Review the generated plan and constraint diagnostics before execution."]
        else:
            summary = (
                f"Optimization did not produce a feasible plan (status: '{response.status}')."
            )
            decisions = []
            next_steps = [
                "Review the reported infeasibility reasons or input validation errors and relax or correct conflicting constraints."
            ]

        return ResultInterpretation(
            problem_type=response.problem_type,
            execution_status=response.status,
            executive_summary=summary,
            key_decisions=decisions,
            constraint_and_feasibility_notes=notes,
            warnings=[response.error_message] if response.error_message else [],
            recommended_next_steps=next_steps,
        )

    payload = {
        "problem_type": response.problem_type,
        "solver_status": response.status,
        "objective_name": diagnostics.objective_name,
        "objective_value": diagnostics.objective_value,
        "diagnostics": diagnostics.model_dump(),
        "solution": response.solution,
    }

    raw_response = generate_response(
        INTERPRETATION_SYSTEM_PROMPT,
        json.dumps(payload),
        json_mode=True,
    )
    interpretation = ResultInterpretation.model_validate_json(
        _strip_json_fences(raw_response)
    )
    if interpretation.problem_type != response.problem_type:
        raise ValueError("AI returned an incorrect problem type during interpretation.")
    return interpretation

# Test the agent
if __name__ == "__main__":

    request = (
        "Assign urgent deliveries first. "
        "Use only refrigerated vehicles for refrigerated goods. "
        "Do not exceed vehicle capacity. "
        "Minimize total delivery travel time."
    )

    result = analyze_business_request(request)

    print("\nBDOptimizer - Business Analysis")
    print(result.model_dump_json(indent=2))