import json

from packages.agents.analyst import agent as analyst_agent
from packages.agents.extraction import agent as extraction_agent
from packages.agents.mapping import agent as mapping_agent
from packages.optimization.solvers.interface import UnimplementedOptimizationEngine
from packages.optimization.validation.contracts import (
    OptimizationRequest,
    OptimizationResponse,
)
from packages.planning.coordinator import coordinate_optimization_workflow


def _write_synthetic_scheduling_csvs(base_dir):
    (base_dir / "machines.csv").write_text("machine_code\nM-01\nM-02\n", encoding="utf-8")
    (base_dir / "outages.csv").write_text(
        "machine_code,downtime_start,downtime_end\nM-01,25,35\n", encoding="utf-8"
    )
    (base_dir / "jobs.csv").write_text(
        "job_id,release_time,due_date,deadline,job_priority,return_duration\n"
        "J-01,0,40,60,2.0,\n",
        encoding="utf-8",
    )
    (base_dir / "operations.csv").write_text(
        "job_id,operation_id\nJ-01,OP-01\nJ-01,OP-02\n", encoding="utf-8"
    )
    (base_dir / "choices.csv").write_text(
        "job_id,operation_id,eligible_machine,processing_time\n"
        "J-01,OP-01,M-01,15\n"
        "J-01,OP-02,M-02,20\n",
        encoding="utf-8",
    )
    (base_dir / "frozen.csv").write_text(
        "job_id,operation_id,machine_code,frozen_start,frozen_end\n"
        "J-01,OP-01,M-01,0,15\n",
        encoding="utf-8",
    )
    return {
        "machines": base_dir / "machines.csv",
        "outages": base_dir / "outages.csv",
        "jobs": base_dir / "jobs.csv",
        "operations": base_dir / "operations.csv",
        "choices": base_dir / "choices.csv",
        "frozen": base_dir / "frozen.csv",
    }


def _mock_agents_for_scheduling(monkeypatch):
    monkeypatch.setattr(
        analyst_agent,
        "generate_response",
        lambda system_prompt, user_prompt, **kwargs: json.dumps(
            {
                "business_domain": "manufacturing",
                "problem_type": "scheduling",
                "decision_type": "production_scheduling",
                "summary": "Schedule job J-01 operations across M-01 and M-02.",
                "objective": "minimize_makespan",
                "required_data": ["machines", "jobs", "operations", "choices"],
                "missing_information": [],
                "clarification_questions": [],
                "is_ambiguous": False,
            }
        )
        if "Business Analyst Agent" in system_prompt
        else json.dumps(
            {
                "problem_type": "scheduling",
                "execution_status": "optimal",
                "executive_summary": "All operations of J-01 were scheduled with makespan 20.",
                "key_decisions": ["J-01:OP-01 on M-01 [0, 15)", "J-01:OP-02 on M-02 [0, 20)"],
                "constraint_and_feasibility_notes": ["No constraint violations detected."],
                "warnings": [],
                "recommended_next_steps": ["Publish schedule to shop floor."],
            }
        ),
    )

    monkeypatch.setattr(
        extraction_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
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
                    }
                ],
                "clarification_questions": [],
                "unsupported_rules": [],
            }
        ),
    )

    table_mappings = iter(
        [
            [("machine_code", "machines[].id")],
            [
                ("machine_code", "machines[].id"),
                ("downtime_start", "machines[].outages[].start"),
                ("downtime_end", "machines[].outages[].end"),
            ],
            [
                ("job_id", "jobs[].id"),
                ("release_time", "jobs[].release"),
                ("due_date", "jobs[].due"),
                ("deadline", "jobs[].deadline"),
                ("job_priority", "jobs[].weight"),
                ("return_duration", "jobs[].return_minutes"),
            ],
            [("job_id", "jobs[].id"), ("operation_id", "jobs[].operations[].id")],
            [
                ("job_id", "jobs[].id"),
                ("operation_id", "jobs[].operations[].id"),
                ("eligible_machine", "jobs[].operations[].choices[].machine"),
                ("processing_time", "jobs[].operations[].choices[].duration"),
            ],
            [
                ("job_id", "jobs[].id"),
                ("operation_id", "jobs[].operations[].id"),
                ("machine_code", "frozen[].machine"),
                ("frozen_start", "frozen[].start"),
                ("frozen_end", "frozen[].end"),
            ],
        ]
    )

    monkeypatch.setattr(
        mapping_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "problem_type": "scheduling",
                "mappings": [
                    {
                        "source_column": src,
                        "suggested_field": dst,
                        "problem_type": "scheduling",
                        "confidence": 0.98,
                        "explanation": f"Standard column {src}",
                        "status": "proposed",
                    }
                    for src, dst in next(table_mappings)
                ],
                "clarification_questions": [],
            }
        ),
    )


def test_e2e_workflow_with_default_engine_solves(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    _mock_agents_for_scheduling(monkeypatch)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan. Job J-01 must finish by minute 60.",
        csv_files=csv_files,
        metadata={"horizon": 100, "objective": "minimize_makespan"},
    )

    assert result.status == "solved"
    assert result.optimization_request is not None
    assert result.optimization_request.input_data.horizon == 100
    assert len(result.optimization_request.input_data.frozen) == 1
    assert result.optimization_response.status == "optimal"
    assert result.diagnostics.is_feasible is True
    assert result.diagnostics.metrics["makespan"] == 35
    assert result.interpretation.execution_status == "optimal"


def test_e2e_workflow_with_explicit_unimplemented_engine(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    _mock_agents_for_scheduling(monkeypatch)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan. Job J-01 must finish by minute 60.",
        csv_files=csv_files,
        metadata={"horizon": 100, "objective": "minimize_makespan"},
        engine=UnimplementedOptimizationEngine(),
    )

    assert result.status == "engine_not_implemented"
    assert result.optimization_response.status == "not_implemented"
    assert result.interpretation.execution_status == "not_implemented"
    assert result.interpretation.key_decisions == []


class _ReferenceTestEngine:
    def solve(self, request: OptimizationRequest) -> OptimizationResponse:
        return OptimizationResponse(
            problem_type=request.problem_type,
            status="optimal",
            objective_name=request.objective,
            objective_value=35.0,
            solution={
                "makespan": 35,
                "assignments": [
                    {
                        "job_id": "J-01",
                        "operation_id": "OP-01",
                        "machine_id": "M-01",
                        "start": 0,
                        "end": 15,
                    },
                    {
                        "job_id": "J-01",
                        "operation_id": "OP-02",
                        "machine_id": "M-02",
                        "start": 15,
                        "end": 35,
                    },
                ],
            },
        )


def test_e2e_workflow_with_injected_engine(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    _mock_agents_for_scheduling(monkeypatch)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan. Job J-01 must finish by minute 60.",
        csv_files=csv_files,
        metadata={"horizon": 100, "objective": "minimize_makespan"},
        engine=_ReferenceTestEngine(),
    )

    assert result.status == "solved"
    assert result.diagnostics.is_feasible is True
    assert result.diagnostics.violations == []
    assert result.diagnostics.metrics["makespan"] == 35
    assert result.interpretation.execution_status == "optimal"
    assert result.stage_history == [
        "analyst",
        "requirements",
        "extraction",
        "mapping_and_ingestion",
        "validation",
        "optimization",
        "diagnostics_and_interpretation",
    ]


def test_e2e_workflow_stops_on_missing_horizon(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    _mock_agents_for_scheduling(monkeypatch)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan.",
        csv_files=csv_files,
        metadata={},
    )

    assert result.status == "needs_clarification"
    assert any("horizon" in q for q in result.clarification_questions)


def test_e2e_workflow_stops_on_ambiguous_unknown_request(monkeypatch):
    monkeypatch.setattr(
        analyst_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "business_domain": "unknown",
                "problem_type": "unknown",
                "decision_type": "unclear",
                "summary": "Ambiguous request",
                "clarification_questions": ["Please specify what you want to optimize."],
            }
        ),
    )

    result = coordinate_optimization_workflow(user_request="Improve our business.")
    assert result.status == "needs_clarification"
    assert result.stage_history == ["analyst"]
    assert len(result.clarification_questions) == 1


def test_e2e_workflow_flags_unsupported_columns_in_mapping_review(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    (tmp_path / "machines.csv").write_text("machine_code,capacity\nM-01,100\nM-02,150\n", encoding="utf-8")

    _mock_agents_for_scheduling(monkeypatch)
    column_to_target = {
        "machine_code": "machines[].id",
        "downtime_start": "machines[].outages[].start",
        "downtime_end": "machines[].outages[].end",
        "job_id": "jobs[].id",
        "release_time": "jobs[].release",
        "due_date": "jobs[].due",
        "deadline": "jobs[].deadline",
        "job_priority": "jobs[].weight",
        "return_duration": "jobs[].return_minutes",
        "operation_id": "jobs[].operations[].id",
        "eligible_machine": "jobs[].operations[].choices[].machine",
        "processing_time": "jobs[].operations[].choices[].duration",
        "frozen_start": "frozen[].start",
        "frozen_end": "frozen[].end",
    }

    def _dynamic_mapping(system_prompt, user_prompt, **kwargs):
        cols = json.loads(user_prompt)["source_columns"]
        mappings = []
        questions = []
        for col in cols:
            if col == "capacity":
                mappings.append(
                    {
                        "source_column": "capacity",
                        "suggested_field": "UNSUPPORTED",
                        "problem_type": "scheduling",
                        "confidence": 0.0,
                        "explanation": "Machine capacity is not supported in scheduling.",
                        "status": "unsupported",
                    }
                )
                questions.append("Machine capacity is unsupported.")
            else:
                mappings.append(
                    {
                        "source_column": col,
                        "suggested_field": column_to_target[col],
                        "problem_type": "scheduling",
                        "confidence": 0.98,
                        "explanation": f"Standard column {col}",
                        "status": "proposed",
                    }
                )
        return json.dumps(
            {
                "problem_type": "scheduling",
                "mappings": mappings,
                "clarification_questions": questions,
            }
        )

    monkeypatch.setattr(mapping_agent, "generate_response", _dynamic_mapping)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan.",
        csv_files=csv_files,
        metadata={"horizon": 100},
    )

    assert result.status == "needs_mapping_review"
    assert any("capacity" in item for item in result.unsupported_items)


class _InfeasibleTestEngine:
    def solve(self, request: OptimizationRequest) -> OptimizationResponse:
        return OptimizationResponse(
            problem_type=request.problem_type,
            status="infeasible",
            objective_name=request.objective,
            infeasibility_reasons=["Machine M-01 outage prevents J-01:OP-01 completion."],
        )


def test_e2e_workflow_handles_infeasible_solver_response(monkeypatch, tmp_path):
    csv_files = _write_synthetic_scheduling_csvs(tmp_path)
    _mock_agents_for_scheduling(monkeypatch)

    result = coordinate_optimization_workflow(
        user_request="Schedule J-01 to minimize makespan.",
        csv_files=csv_files,
        metadata={"horizon": 100},
        engine=_InfeasibleTestEngine(),
        use_llm_interpretation=False,
    )

    assert result.status == "infeasible"
    assert result.diagnostics.is_feasible is False
    assert result.diagnostics.has_solution is False
    assert result.interpretation.execution_status == "infeasible"
    assert result.interpretation.key_decisions == []


def test_e2e_workflow_inventory_structured_available_data(monkeypatch):
    monkeypatch.setattr(
        analyst_agent,
        "generate_response",
        lambda system_prompt, user_prompt, **kwargs: json.dumps(
            {
                "business_domain": "retail",
                "problem_type": "inventory",
                "decision_type": "replenishment",
                "summary": "Plan inventory replenishment.",
                "objective": "minimize_cost",
            }
        )
        if "Business Analyst Agent" in system_prompt
        else json.dumps(
            {
                "problem_type": "inventory",
                "execution_status": "optimal",
                "executive_summary": "Inventory plan solved with optimal cost 0.",
                "key_decisions": ["Use initial stock of 100 units to satisfy demand 80."],
                "constraint_and_feasibility_notes": ["No constraint violations detected."],
                "warnings": [],
                "recommended_next_steps": ["Review replenishment schedule."],
            }
        ),
    )
    monkeypatch.setattr(
        extraction_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "problem_type": "inventory",
                "rules": [
                    {
                        "problem_type": "inventory",
                        "constraint_type": "safety_stock",
                        "severity": "hard",
                        "parameters": {"safety_stock": 50},
                        "source_text": "Maintain 50 units safety stock.",
                        "status": "proposed",
                        "clarification": None,
                    }
                ],
                "clarification_questions": [],
                "unsupported_rules": [],
            }
        ),
    )

    inventory_data = {
        "currency": "INR",
        "storage_capacity": 1000,
        "items": [
            {
                "id": "SKU-1",
                "initial": 100,
                "lead_periods": 1,
                "periods": [
                    {"demand": 80, "max_order": 300, "unit_cost_minor": 500}
                ],
            }
        ],
    }

    result = coordinate_optimization_workflow(
        user_request="Minimize replenishment cost while maintaining 50 units safety stock.",
        available_data=inventory_data,
        metadata={"currency": "INR", "storage_capacity": 1000},
    )

    assert result.status == "solved"
    assert result.diagnostics.is_feasible is True
    assert result.requirements.missing_datasets == []
    assert result.validation.is_complete is True
    assert result.optimization_request.problem_type == "inventory"
    assert len(result.optimization_request.extracted_rules) == 1
