from pathlib import Path
from typing import Any

from packages.agents.analyst.agent import (
    analyze_business_request,
    interpret_optimization_result,
)
from packages.agents.extraction.agent import extract_business_rules
from packages.agents.mapping.models import DataMappingResult
from packages.agents.requirements.agent import organize_requirements
from packages.ingestion.mapper import map_and_ingest_csvs
from packages.ingestion.models import SchedulingInput
from packages.optimization.diagnostics.diagnostics import diagnose_optimization_result
from packages.optimization.solvers.interface import (
    BDOptimizerEngineAdapter,
    OptimizationEngine,
)
from packages.optimization.validation.contracts import (
    OptimizationRequest,
    validate_optimization_request,
)
from packages.planning.models import PlanningWorkflowResult


def _infer_scheduling_objective(
    explicit_objective: str | None,
    analysis_objective: str | None,
    extracted_constraint_types: set[str],
) -> str:
    if explicit_objective:
        return explicit_objective
    if analysis_objective:
        normalized = analysis_objective.strip().lower()
        if "tardiness" in normalized or "due" in normalized:
            return "weighted_tardiness"
        if "makespan" in normalized:
            return "makespan"
    if "preferred_completion_time" in extracted_constraint_types:
        return "weighted_tardiness"
    return "makespan"


def _check_rule_data_consistency(
    problem_type: str,
    extracted_constraint_types: set[str],
    engine_input: SchedulingInput | dict[str, Any],
) -> list[str]:
    """Return informational notes if extracted rules reference fields absent in the dataset."""
    notes: list[str] = []
    if problem_type == "scheduling" and isinstance(engine_input, SchedulingInput):
        if "contractual_deadline" in extracted_constraint_types and not any(
            job.deadline is not None for job in engine_input.jobs
        ):
            notes.append(
                "Extraction identified 'contractual_deadline', but no jobs define a deadline."
            )
        if "machine_maintenance" in extracted_constraint_types and not any(
            machine.outages for machine in engine_input.machines
        ):
            notes.append(
                "Extraction identified 'machine_maintenance', but no machine outages were provided."
            )
        if "frozen_assignment" in extracted_constraint_types and not engine_input.frozen:
            notes.append(
                "Extraction identified 'frozen_assignment', but no frozen assignments were provided."
            )
    return notes


def coordinate_optimization_workflow(
    user_request: str,
    csv_files: dict[str, str | Path] | None = None,
    available_data: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    confirmed_mappings: dict[str, DataMappingResult] | None = None,
    allow_needs_confirmation: bool = False,
    engine: OptimizationEngine | None = None,
    use_llm_interpretation: bool = True,
) -> PlanningWorkflowResult:
    """
    Coordinate all BDOptimizer agents, data ingestion, optimization execution,
    deterministic diagnostics, and business-level interpretation.
    """
    metadata = dict(metadata or {})
    stage_history: list[str] = []
    unsupported_items: list[str] = []
    clarification_questions: list[str] = []

    # 1. Analyst Agent
    stage_history.append("analyst")
    analysis = analyze_business_request(user_request)
    clarification_questions.extend(analysis.clarification_questions)

    if analysis.problem_type == "unknown":
        return PlanningWorkflowResult(
            status="needs_clarification",
            analysis=analysis,
            clarification_questions=list(
                dict.fromkeys(
                    clarification_questions
                    or ["Please clarify your optimization problem type and business objective."]
                )
            ),
            stage_history=stage_history,
        )

    problem_type = analysis.problem_type

    # 2. Requirements Agent
    stage_history.append("requirements")
    provided_datasets: list[str] | None = None
    if csv_files is not None:
        provided_datasets = list(csv_files.keys())
    elif available_data is not None:
        provided_datasets = list(available_data.keys())
        if (
            problem_type == "inventory"
            and isinstance(available_data.get("items"), list)
            and any(
                isinstance(item, dict) and item.get("periods")
                for item in available_data["items"]
            )
            and "periods" not in provided_datasets
        ):
            provided_datasets.append("periods")

    requirements = organize_requirements(
        analysis=analysis,
        available_datasets=provided_datasets,
        metadata=metadata,
    )
    clarification_questions.extend(requirements.clarification_questions)

    # 3. Extraction Agent
    stage_history.append("extraction")
    extraction = extract_business_rules(user_request, problem_type)
    unsupported_items.extend(extraction.unsupported_rules)
    clarification_questions.extend(extraction.clarification_questions)
    for rule in extraction.rules:
        if rule.status == "needs_clarification" and rule.clarification:
            clarification_questions.append(rule.clarification)

    extracted_types = {
        rule.constraint_type
        for rule in extraction.rules
        if rule.status != "unsupported"
    }

    resolved_objective = requirements.objective
    if problem_type == "scheduling":
        resolved_objective = _infer_scheduling_objective(
            explicit_objective=metadata.get("objective"),
            analysis_objective=analysis.objective,
            extracted_constraint_types=extracted_types,
        )

    # Stop before ingestion if no data was supplied or required datasets/metadata are missing
    if csv_files is None and available_data is None:
        return PlanningWorkflowResult(
            status="needs_clarification",
            analysis=analysis,
            requirements=requirements,
            extraction=extraction,
            clarification_questions=list(
                dict.fromkeys(
                    clarification_questions
                    or [
                        f"Please provide the required datasets for '{problem_type}': "
                        f"{requirements.required_datasets}."
                    ]
                )
            ),
            unsupported_items=unsupported_items,
            stage_history=stage_history,
        )

    if csv_files is not None and (requirements.missing_datasets or requirements.missing_metadata):
        return PlanningWorkflowResult(
            status="needs_clarification",
            analysis=analysis,
            requirements=requirements,
            extraction=extraction,
            clarification_questions=list(dict.fromkeys(clarification_questions)),
            unsupported_items=unsupported_items,
            stage_history=stage_history,
        )

    # 4. Mapping Agent + Data Ingestion
    mapping_bundle = None
    engine_input: SchedulingInput | dict[str, Any] | None = available_data

    if csv_files is not None:
        stage_history.append("mapping_and_ingestion")
        mapping_bundle = map_and_ingest_csvs(
            csv_files=csv_files,
            problem_type=problem_type,
            horizon=metadata.get("horizon"),
            objective=resolved_objective,
            confirmed_mappings=confirmed_mappings,
            allow_needs_confirmation=allow_needs_confirmation,
        )
        clarification_questions.extend(mapping_bundle.clarification_questions)

        for issue in mapping_bundle.issues:
            if issue.status in ("unsupported", "incompatible_target"):
                unsupported_items.append(
                    f"{issue.table}.{issue.source_column}: {issue.explanation}"
                )

        if mapping_bundle.status != "ready":
            return PlanningWorkflowResult(
                status="needs_mapping_review",
                analysis=analysis,
                requirements=requirements,
                extraction=extraction,
                mapping_bundle=mapping_bundle,
                clarification_questions=list(dict.fromkeys(clarification_questions)),
                unsupported_items=unsupported_items,
                stage_history=stage_history,
            )

        if problem_type == "scheduling":
            engine_input = mapping_bundle.scheduling_input
        elif engine_input is None:
            return PlanningWorkflowResult(
                status="validation_failed",
                analysis=analysis,
                requirements=requirements,
                extraction=extraction,
                mapping_bundle=mapping_bundle,
                clarification_questions=list(dict.fromkeys(clarification_questions)),
                unsupported_items=unsupported_items,
                validation_errors=[
                    f"CSV-to-engine assembly is currently implemented for 'scheduling' only; "
                    f"pass structured 'available_data' matching REQUIRED_FIELDS['{problem_type}'] "
                    f"for '{problem_type}' workflows."
                ],
                stage_history=stage_history,
            )

    if engine_input is None:
        return PlanningWorkflowResult(
            status="needs_clarification",
            analysis=analysis,
            requirements=requirements,
            extraction=extraction,
            mapping_bundle=mapping_bundle,
            clarification_questions=list(dict.fromkeys(clarification_questions)),
            unsupported_items=unsupported_items,
            stage_history=stage_history,
        )

    # 5. Optimization Request Construction & Validation
    stage_history.append("validation")
    consistency_notes = _check_rule_data_consistency(
        problem_type=problem_type,
        extracted_constraint_types=extracted_types,
        engine_input=engine_input,
    )
    if unsupported_items:
        consistency_notes.append(
            f"Unsupported business rules or columns excluded from engine input: {unsupported_items}."
        )

    optimization_request = OptimizationRequest(
        problem_type=problem_type,
        objective=resolved_objective,
        input_data=engine_input,
        extracted_rules=extraction.rules,
        metadata=metadata,
        notes=consistency_notes,
    )

    validation = validate_optimization_request(optimization_request)
    if validation.status != "ready_for_formulation":
        return PlanningWorkflowResult(
            status="validation_failed",
            analysis=analysis,
            requirements=requirements,
            extraction=extraction,
            mapping_bundle=mapping_bundle,
            validation=validation,
            optimization_request=optimization_request,
            clarification_questions=list(
                dict.fromkeys(clarification_questions + validation.clarification_questions)
            ),
            unsupported_items=unsupported_items,
            validation_errors=validation.missing_fields + validation.invalid_fields,
            stage_history=stage_history,
        )

    # 6. Optimization Engine Execution
    stage_history.append("optimization")
    active_engine = engine if engine is not None else BDOptimizerEngineAdapter()
    optimization_response = active_engine.solve(optimization_request)

    # 7. Diagnostics & Result Interpretation
    stage_history.append("diagnostics_and_interpretation")
    diagnostics = diagnose_optimization_result(optimization_request, optimization_response)
    interpretation = interpret_optimization_result(
        response=optimization_response,
        diagnostics=diagnostics,
        use_llm=use_llm_interpretation,
    )

    status_map = {
        "optimal": "solved",
        "feasible": "solved",
        "infeasible": "infeasible",
        "not_implemented": "engine_not_implemented",
        "invalid_input": "validation_failed",
        "error": "engine_error",
    }

    return PlanningWorkflowResult(
        status=status_map[optimization_response.status],
        analysis=analysis,
        requirements=requirements,
        extraction=extraction,
        mapping_bundle=mapping_bundle,
        validation=validation,
        optimization_request=optimization_request,
        optimization_response=optimization_response,
        diagnostics=diagnostics,
        interpretation=interpretation,
        clarification_questions=list(dict.fromkeys(clarification_questions)),
        unsupported_items=unsupported_items,
        stage_history=stage_history,
    )
