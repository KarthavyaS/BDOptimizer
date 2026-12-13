from typing import Literal

from pydantic import BaseModel, Field


ProblemType = Literal[
    "allocation",
    "inventory",
    "routing",
    "scheduling"
]


class ColumnMapping(BaseModel):

    source_column: str

    suggested_field: str

    problem_type: ProblemType

    confidence: float = Field(
        ge=0,
        le=1
    )

    explanation: str

    status: Literal[
        "proposed",
        "needs_confirmation",
        "unsupported"
    ]


class DataMappingResult(BaseModel):

    problem_type: ProblemType

    mappings: list[ColumnMapping] = Field(
        default_factory=list
    )

    clarification_questions: list[str] = Field(
        default_factory=list
    )