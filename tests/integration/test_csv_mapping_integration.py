import json
from packages.agents.mapping import agent as mapping_agent
from packages.ingestion.mapper import map_and_ingest_csvs
from packages.ingestion.models import SchedulingInput


def _make_mapping(source, target, problem_type="scheduling", confidence=0.95, status="proposed"):
    return {
        "source_column": source,
        "suggested_field": target,
        "problem_type": problem_type,
        "confidence": confidence,
        "explanation": f"Mapped {source} to {target}",
        "status": status,
    }


def test_map_and_ingest_custom_scheduling_columns(monkeypatch, tmp_path):
    (tmp_path / "machines.csv").write_text("equipment_id\nM-01\n", encoding="utf-8")
    (tmp_path / "jobs.csv").write_text("work_order,target_due\nJ-01,40\n", encoding="utf-8")
    (tmp_path / "operations.csv").write_text("work_order,op_code\nJ-01,OP-01\n", encoding="utf-8")
    (tmp_path / "choices.csv").write_text(
        "work_order,op_code,equipment_id,proc_mins\nJ-01,OP-01,M-01,15\n",
        encoding="utf-8",
    )

    responses = iter(
        [
            {
                "problem_type": "scheduling",
                "mappings": [_make_mapping("equipment_id", "machines[].id")],
                "clarification_questions": [],
            },
            {
                "problem_type": "scheduling",
                "mappings": [
                    _make_mapping("work_order", "jobs[].id"),
                    _make_mapping("target_due", "jobs[].due"),
                ],
                "clarification_questions": [],
            },
            {
                "problem_type": "scheduling",
                "mappings": [
                    _make_mapping("work_order", "jobs[].id"),
                    _make_mapping("op_code", "jobs[].operations[].id"),
                ],
                "clarification_questions": [],
            },
            {
                "problem_type": "scheduling",
                "mappings": [
                    _make_mapping("work_order", "jobs[].id"),
                    _make_mapping("op_code", "jobs[].operations[].id"),
                    _make_mapping("equipment_id", "jobs[].operations[].choices[].machine"),
                    _make_mapping("proc_mins", "jobs[].operations[].choices[].duration"),
                ],
                "clarification_questions": [],
            },
        ]
    )
    monkeypatch.setattr(
        mapping_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(next(responses)),
    )

    bundle = map_and_ingest_csvs(
        csv_files={
            "machines": tmp_path / "machines.csv",
            "jobs": tmp_path / "jobs.csv",
            "operations": tmp_path / "operations.csv",
            "choices": tmp_path / "choices.csv",
        },
        problem_type="scheduling",
        horizon=100,
        objective="weighted_tardiness",
    )

    assert bundle.status == "ready"
    assert isinstance(bundle.scheduling_input, SchedulingInput)
    assert bundle.scheduling_input.machines[0].id == "M-01"
    assert bundle.scheduling_input.jobs[0].id == "J-01"
    assert bundle.scheduling_input.jobs[0].due == 40
    assert bundle.scheduling_input.jobs[0].operations[0].choices[0].duration == 15


def test_map_and_ingest_flags_unsupported_capacity_column(monkeypatch, tmp_path):
    (tmp_path / "machines.csv").write_text("machine_code,capacity\nM-01,100\n", encoding="utf-8")

    monkeypatch.setattr(
        mapping_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "problem_type": "scheduling",
                "mappings": [
                    _make_mapping("machine_code", "machines[].id"),
                    _make_mapping("capacity", "UNSUPPORTED", confidence=0.0, status="unsupported"),
                ],
                "clarification_questions": ["Machine capacity is not supported in scheduling."],
            }
        ),
    )

    bundle = map_and_ingest_csvs(
        csv_files={"machines": tmp_path / "machines.csv"},
        problem_type="scheduling",
        horizon=100,
    )

    assert bundle.status == "unsupported_columns"
    assert bundle.scheduling_input is None
    assert any(issue.source_column == "capacity" for issue in bundle.issues)


def test_map_and_ingest_allocation_multi_mapping(monkeypatch, tmp_path):
    (tmp_path / "lanes.csv").write_text(
        "source_warehouse_id,destination_store_id,shipping_cost_minor\nWH-1,ST-1,250\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        mapping_agent,
        "generate_response",
        lambda *args, **kwargs: json.dumps(
            {
                "problem_type": "allocation",
                "mappings": [
                    _make_mapping("source_warehouse_id", "supplies[].id", problem_type="allocation"),
                    _make_mapping("source_warehouse_id", "lanes[].source", problem_type="allocation"),
                    _make_mapping("destination_store_id", "demands[].id", problem_type="allocation"),
                    _make_mapping("destination_store_id", "lanes[].demand", problem_type="allocation"),
                    _make_mapping("shipping_cost_minor", "lanes[].unit_cost_minor", problem_type="allocation"),
                ],
                "clarification_questions": [],
            }
        ),
    )

    bundle = map_and_ingest_csvs(
        csv_files={"lanes": tmp_path / "lanes.csv"},
        problem_type="allocation",
    )

    assert bundle.status == "ready"
    row = bundle.normalized_tables["lanes"][0]
    assert row["supplies[].id"] == "WH-1"
    assert row["lanes[].source"] == "WH-1"
    assert row["demands[].id"] == "ST-1"
    assert row["lanes[].demand"] == "ST-1"
    assert row["lanes[].unit_cost_minor"] == "250"
