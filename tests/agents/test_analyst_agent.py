import json
import pytest

from packages.agents.analyst import agent
from packages.optimization.diagnostics.diagnostics import DiagnosticReport
from packages.optimization.validation.contracts import (
    ConstraintViolation,
    OptimizationResponse,
)


def _mock_llm(monkeypatch, payload):
    monkeypatch.setattr(
        agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(payload),
    )


@pytest.mark.parametrize(
    "domain,problem_type,decision_type,objective",
    [
        ("manufacturing", "scheduling", "production_scheduling", "minimize_makespan"),
        ("retail", "allocation", "stock_transfer", "minimize_cost"),
        ("retail", "inventory", "replenishment", "minimize_cost"),
        ("logistics", "routing", "vehicle_routing", "minimize_travel_time"),
    ],
)
def test_analyze_all_four_problem_types(
    monkeypatch, domain, problem_type, decision_type, objective
):
    _mock_llm(
        monkeypatch,
        {
            "business_domain": domain,
            "problem_type": problem_type,
            "decision_type": decision_type,
            "summary": f"Test {problem_type} summary",
            "objective": objective,
            "required_data": ["records"],
            "missing_information": [],
            "clarification_questions": [],
            "is_ambiguous": False,
        },
    )

    result = agent.analyze_business_request(f"Optimize {problem_type}")
    assert result.business_domain == domain
    assert result.problem_type == problem_type
    assert result.objective == objective
    assert result.is_ambiguous is False


def test_analyze_unknown_marks_ambiguous(monkeypatch):
    _mock_llm(
        monkeypatch,
        {
            "business_domain": "unknown",
            "problem_type": "unknown",
            "decision_type": "unclear",
            "summary": "Unclear request",
            "clarification_questions": ["What operational decision do you want to optimize?"],
        },
    )

    result = agent.analyze_business_request("Help improve operations")
    assert result.problem_type == "unknown"
    assert result.is_ambiguous is True
    assert len(result.clarification_questions) == 1


def test_analyze_rejects_empty_request():
    with pytest.raises(ValueError, match="cannot be empty"):
        agent.analyze_business_request("   ")


def test_interpret_not_implemented_never_fabricates_solution():
    response = OptimizationResponse(
        problem_type="scheduling",
        status="not_implemented",
        objective_name="minimize_makespan",
        error_message="Solver not implemented yet.",
    )
    diagnostics = DiagnosticReport(
        problem_type="scheduling",
        solver_status="not_implemented",
        is_feasible=False,
        has_solution=False,
        objective_name="minimize_makespan",
        summary_points=["Optimization engine solver is not implemented yet."],
    )

    result = agent.interpret_optimization_result(response, diagnostics, use_llm=True)
    assert result.execution_status == "not_implemented"
    assert result.key_decisions == []
    assert "not yet implemented" in result.executive_summary.lower()


def test_interpret_infeasible_deterministic():
    response = OptimizationResponse(
        problem_type="scheduling",
        status="infeasible",
        infeasibility_reasons=["Deadline for J-01 cannot be met after outage."],
        violations=[
            ConstraintViolation(
                constraint_type="contractual_deadline",
                message="J-01 finishes at 55 > deadline 50.",
                entity_id="J-01",
            )
        ],
    )
    diagnostics = DiagnosticReport(
        problem_type="scheduling",
        solver_status="infeasible",
        is_feasible=False,
        has_solution=False,
        violations=response.violations,
        infeasibility_reasons=response.infeasibility_reasons,
        summary_points=["Infeasibility reason: Deadline for J-01 cannot be met after outage."],
    )

    result = agent.interpret_optimization_result(response, diagnostics, use_llm=False)
    assert result.execution_status == "infeasible"
    assert result.key_decisions == []
    assert any("J-01" in note for note in result.constraint_and_feasibility_notes)
