
import json
import pytest

from packages.agents.mapping import agent


def mock_response(monkeypatch, response):
    """Replace the LLM call with a controlled JSON response."""
    monkeypatch.setattr(
        agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(response)
    )


def make_mapping(source, target, confidence=0.95,
                 status="proposed", explanation="Test mapping"):

    return {
        "source_column": source,
        "suggested_field": target,
        "problem_type": "scheduling",
        "confidence": confidence,
        "explanation": explanation,
        "status": status
    }


# TEST 1: Valid mapping response
def test_valid_mapping(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping("machine_code", "machines[].id")
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    result = agent.map_business_columns(
        ["machine_code"],
        "scheduling"
    )

    assert result.problem_type == "scheduling"
    assert len(result.mappings) == 1
    assert result.mappings[0].suggested_field == "machines[].id"


# TEST 2: Unsupported source column
def test_unsupported_column(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping(
                "employee_name",
                "UNSUPPORTED",
                confidence=0.0,
                status="unsupported"
            )
        ],
        "clarification_questions": [
            "No matching scheduling field was found."
        ]
    }

    mock_response(monkeypatch, response)

    result = agent.map_business_columns(
        ["employee_name"],
        "scheduling"
    )

    assert result.mappings[0].status == "unsupported"
    assert result.mappings[0].suggested_field == "UNSUPPORTED"


# TEST 3: Low-confidence mapping requires confirmation
def test_low_confidence_mapping(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping(
                "priority_level",
                "jobs[].weight",
                confidence=0.35,
                status="needs_confirmation"
            )
        ],
        "clarification_questions": [
            "Does priority_level represent job weight?"
        ]
    }

    mock_response(monkeypatch, response)

    result = agent.map_business_columns(
        ["priority_level"],
        "scheduling"
    )

    mapping = result.mappings[0]

    assert mapping.confidence == 0.35
    assert mapping.status == "needs_confirmation"
    assert len(result.clarification_questions) > 0


# TEST 4: Invalid target field must be rejected
def test_invalid_target_field(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping(
                "machine_code",
                "machines[].invalid_field"
            )
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    with pytest.raises(ValueError, match="Unsupported target field"):

        agent.map_business_columns(
            ["machine_code"],
            "scheduling"
        )


# TEST 5: Multiple mappings from one source column
def test_multiple_mappings_from_one_source(monkeypatch):

    response = {
        "problem_type": "allocation",
        "mappings": [
            {
                "source_column": "source_warehouse_id",
                "suggested_field": "supplies[].id",
                "problem_type": "allocation",
                "confidence": 0.95,
                "explanation": "Identifies the supply warehouse.",
                "status": "proposed"
            },
            {
                "source_column": "source_warehouse_id",
                "suggested_field": "lanes[].source",
                "problem_type": "allocation",
                "confidence": 0.95,
                "explanation": "Identifies the lane source.",
                "status": "proposed"
            }
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    result = agent.map_business_columns(
        ["source_warehouse_id"],
        "allocation"
    )

    assert len(result.mappings) == 2

    targets = [
        mapping.suggested_field
        for mapping in result.mappings
    ]

    assert "supplies[].id" in targets
    assert "lanes[].source" in targets




# TEST 6: Missing source columns must be rejected
def test_missing_source_column(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping("machine_code", "machines[].id")
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    with pytest.raises(
        ValueError,
        match="Missing mappings for source columns"
    ):
        agent.map_business_columns(
            ["machine_code", "job_id"],
            "scheduling"
        )

def test_duplicate_mapping_rejected(monkeypatch):

    mapping = make_mapping("machine_code", "machines[].id")

    response = {
        "problem_type": "scheduling",
        "mappings": [mapping, mapping],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    with pytest.raises(ValueError, match="Duplicate"):
        agent.map_business_columns(
            ["machine_code"],
            "scheduling"
        )

def test_low_confidence_proposed_rejected(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping(
                "machine_code",
                "machines[].id",
                confidence=0.35,
                status="proposed"
            )
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    with pytest.raises(ValueError, match="confidence"):
        agent.map_business_columns(
            ["machine_code"],
            "scheduling"
        )

def test_high_confidence_needs_confirmation_rejected(monkeypatch):

    response = {
        "problem_type": "scheduling",
        "mappings": [
            make_mapping(
                "machine_code",
                "machines[].id",
                confidence=0.95,
                status="needs_confirmation"
            )
        ],
        "clarification_questions": []
    }

    mock_response(monkeypatch, response)

    with pytest.raises(ValueError, match="confidence"):
        agent.map_business_columns(
            ["machine_code"],
            "scheduling"
        )


