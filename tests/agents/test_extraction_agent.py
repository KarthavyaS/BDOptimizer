import json
import pytest

from packages.agents.extraction import agent


def _mock_llm(monkeypatch, payload):
    monkeypatch.setattr(
        agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(payload),
    )


def test_extract_scheduling_rules_and_unsupported_rules(monkeypatch):
    _mock_llm(
        monkeypatch,
        {
            "problem_type": "scheduling",
            "rules": [
                {
                    "problem_type": "scheduling",
                    "constraint_type": "contractual_deadline",
                    "severity": "hard",
                    "parameters": {"job_id": "J-01", "deadline": 60},
                    "source_text": "Job J-01 must finish by minute 60.",
                    "status": "proposed",
                    "clarification": None,
                },
                {
                    "problem_type": "scheduling",
                    "constraint_type": "preferred_completion_time",
                    "severity": "soft",
                    "parameters": {"job_id": "J-01", "due": 45},
                    "source_text": "Prefer finishing J-01 by minute 45.",
                    "status": "proposed",
                    "clarification": None,
                },
            ],
            "clarification_questions": [],
            "unsupported_rules": ["Limit total factory electricity usage per hour."],
        },
    )

    result = agent.extract_business_rules(
        "Job J-01 must finish by minute 60. Prefer finishing J-01 by minute 45. "
        "Limit total factory electricity usage per hour.",
        "scheduling",
    )
    assert result.problem_type == "scheduling"
    assert len(result.rules) == 2
    assert result.rules[0].severity == "hard"
    assert result.rules[1].severity == "soft"
    assert len(result.unsupported_rules) == 1


def test_extract_rejects_unsupported_constraint_type(monkeypatch):
    _mock_llm(
        monkeypatch,
        {
            "problem_type": "routing",
            "rules": [
                {
                    "problem_type": "routing",
                    "constraint_type": "refrigerated_compatibility",
                    "severity": "hard",
                    "parameters": {},
                    "source_text": "Use refrigerated vehicles only.",
                    "status": "proposed",
                    "clarification": None,
                }
            ],
            "clarification_questions": [],
            "unsupported_rules": [],
        },
    )

    with pytest.raises(ValueError, match="Unsupported constraint returned"):
        agent.extract_business_rules("Use refrigerated vehicles only.", "routing")
