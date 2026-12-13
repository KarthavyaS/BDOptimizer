from typing import Literal

from pydantic import BaseModel, Field, field_validator


class BusinessAnalysis(BaseModel):
    """Structured understanding of a user's business optimization request."""

    business_domain: Literal[
        "retail",
        "logistics",
        "manufacturing",
        "unknown",
    ]

    problem_type: Literal[
        "allocation",
        "inventory",
        "routing",
        "scheduling",
        "unknown",
    ]

    decision_type: str

    summary: str

    objective: str | None = None

    required_data: list[str] = Field(default_factory=list)

    missing_information: list[str] = Field(default_factory=list)

    clarification_questions: list[str] = Field(default_factory=list)

    is_ambiguous: bool = False

    @field_validator("business_domain", "problem_type", mode="before")
    @classmethod
    def normalize_values(cls, value):
        if not isinstance(value, str):
            return value

        value = value.strip().lower()

        aliases = {
            "resource allocation": "allocation",
            "stock allocation": "allocation",
            "inventory replenishment": "inventory",
            "vehicle routing": "routing",
            "vehicle assignment": "routing",
            "production scheduling": "scheduling",
        }

        return aliases.get(value, value)


class ResultInterpretation(BaseModel):
    """Business-friendly explanation grounded strictly in optimization engine diagnostics."""

    problem_type: Literal[
        "allocation",
        "inventory",
        "routing",
        "scheduling",
    ]
    execution_status: str
    executive_summary: str
    key_decisions: list[str] = Field(default_factory=list)
    constraint_and_feasibility_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
