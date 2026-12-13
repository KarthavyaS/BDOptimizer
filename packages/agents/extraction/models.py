from typing import Any, Literal

from pydantic import BaseModel, Field


ProblemType = Literal[
    "allocation",
    "inventory",
    "routing",
    "scheduling"
]


class RuleProposal(BaseModel):

    problem_type: ProblemType

    constraint_type: str

    severity: Literal["hard", "soft"]

    parameters: dict[str, Any] = Field(
        default_factory=dict
    )

    source_text: str

    status: Literal[
        "proposed",
        "needs_clarification",
        "unsupported"
    ] = "proposed"

    clarification: str | None = None


class RuleExtractionResult(BaseModel):

    problem_type: ProblemType

    rules: list[RuleProposal] = Field(
        default_factory=list
    )

    clarification_questions: list[str] = Field(
        default_factory=list
    )

    unsupported_rules: list[str] = Field(
        default_factory=list
    )