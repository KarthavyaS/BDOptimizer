from typing import Literal

from pydantic import BaseModel, Field


ProblemType = Literal[
    "allocation",
    "inventory",
    "routing",
    "scheduling"
]


class RequirementsResult(BaseModel):

    problem_type: ProblemType

    is_complete: bool

    missing_fields: list[str] = Field(
        default_factory=list
    )

    invalid_fields: list[str] = Field(
        default_factory=list
    )

    clarification_questions: list[str] = Field(
        default_factory=list
    )

    status: Literal[
        "needs_information",
        "invalid_data",
        "ready_for_formulation"
    ]


class OrganizedRequirements(BaseModel):
    """Structured problem requirements prepared for extraction and planning."""

    problem_type: ProblemType

    business_domain: str = "unknown"

    objective: str | None = None

    supported_objectives: list[str] = Field(default_factory=list)

    required_top_level_fields: list[str] = Field(default_factory=list)

    required_datasets: list[str] = Field(default_factory=list)

    optional_datasets: list[str] = Field(default_factory=list)

    relevant_constraint_categories: list[str] = Field(default_factory=list)

    provided_datasets: list[str] = Field(default_factory=list)

    missing_datasets: list[str] = Field(default_factory=list)

    missing_metadata: list[str] = Field(default_factory=list)

    clarification_questions: list[str] = Field(default_factory=list)

    status: Literal[
        "needs_information",
        "ready_for_extraction"
    ]