from typing import Literal

from pydantic import BaseModel, Field

from packages.agents.analyst.models import BusinessAnalysis, ResultInterpretation
from packages.agents.extraction.models import RuleExtractionResult
from packages.agents.requirements.models import OrganizedRequirements, RequirementsResult
from packages.ingestion.mapper import MappedCSVBundle
from packages.optimization.diagnostics.diagnostics import DiagnosticReport
from packages.optimization.validation.contracts import (
    OptimizationRequest,
    OptimizationResponse,
)

WorkflowStatus = Literal[
    "needs_clarification",
    "needs_mapping_review",
    "validation_failed",
    "solved",
    "infeasible",
    "engine_not_implemented",
    "engine_error",
]


class PlanningWorkflowResult(BaseModel):
    """End-to-end state and outputs produced by the Planning Coordinator."""

    status: WorkflowStatus
    analysis: BusinessAnalysis | None = None
    requirements: OrganizedRequirements | None = None
    extraction: RuleExtractionResult | None = None
    mapping_bundle: MappedCSVBundle | None = None
    validation: RequirementsResult | None = None
    optimization_request: OptimizationRequest | None = None
    optimization_response: OptimizationResponse | None = None
    diagnostics: DiagnosticReport | None = None
    interpretation: ResultInterpretation | None = None
    clarification_questions: list[str] = Field(default_factory=list)
    unsupported_items: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)
    stage_history: list[str] = Field(default_factory=list)
