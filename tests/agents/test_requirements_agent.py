import pytest

from packages.agents.analyst.models import BusinessAnalysis
from packages.agents.requirements.agent import check_requirements, organize_requirements


def test_check_requirements_inventory_complete():
    data = {
        "currency": "INR",
        "storage_capacity": 1000,
        "items": [
            {
                "id": "ITEM-1",
                "initial": 100,
                "lead_periods": 1,
                "periods": [
                    {"demand": 50, "max_order": 200, "unit_cost_minor": 100}
                ],
            }
        ],
    }
    result = check_requirements("inventory", data)
    assert result.is_complete is True
    assert result.status == "ready_for_formulation"


def test_check_requirements_scheduling_due_optional_for_makespan():
    data = {
        "horizon": 100,
        "objective": "minimize_makespan",
        "machines": [{"id": "M-01"}],
        "jobs": [
            {
                "id": "J-01",
                "due": None,
                "operations": [
                    {"id": "OP-01", "choices": [{"machine": "M-01", "duration": 10}]}
                ],
            }
        ],
    }
    result = check_requirements("scheduling", data)
    assert result.is_complete is True
    assert result.status == "ready_for_formulation"


def test_check_requirements_scheduling_due_required_for_weighted_tardiness():
    data = {
        "horizon": 100,
        "objective": "weighted_tardiness",
        "machines": [{"id": "M-01"}],
        "jobs": [
            {
                "id": "J-01",
                "due": None,
                "operations": [
                    {"id": "OP-01", "choices": [{"machine": "M-01", "duration": 10}]}
                ],
            }
        ],
    }
    result = check_requirements("scheduling", data)
    assert result.is_complete is False
    assert "jobs[0].due" in result.missing_fields


def test_check_requirements_routing_invalid_matrix():
    data = {
        "vehicles": [{"id": "V-01", "capacity": 100, "return_by": 480}],
        "stops": [{"id": "S-01", "units": 20, "latest": 300}],
        "travel_minutes": [[0]],
    }
    result = check_requirements("routing", data)
    assert result.is_complete is False
    assert result.status == "invalid_data"
    assert any("travel_minutes" in item for item in result.invalid_fields)


def test_organize_requirements_identifies_missing_metadata_and_datasets():
    analysis = BusinessAnalysis(
        business_domain="manufacturing",
        problem_type="scheduling",
        decision_type="production_scheduling",
        summary="Schedule shop floor jobs",
        objective="minimize_makespan",
    )
    organized = organize_requirements(
        analysis=analysis,
        available_datasets=["machines", "jobs"],
        metadata={},
    )
    assert organized.status == "needs_information"
    assert "horizon" in organized.missing_metadata
    assert "operations" in organized.missing_datasets
    assert "choices" in organized.missing_datasets
    assert "machine_eligibility" in organized.relevant_constraint_categories


def test_organize_requirements_ready():
    analysis = BusinessAnalysis(
        business_domain="manufacturing",
        problem_type="scheduling",
        decision_type="production_scheduling",
        summary="Schedule shop floor jobs",
        objective="minimize_makespan",
    )
    organized = organize_requirements(
        analysis=analysis,
        available_datasets=["machines", "jobs", "operations", "choices"],
        metadata={"horizon": 120, "objective": "minimize_makespan"},
    )
    assert organized.status == "ready_for_extraction"
    assert organized.missing_metadata == []
    assert organized.missing_datasets == []
