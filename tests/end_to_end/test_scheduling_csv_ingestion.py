from packages.ingestion.assembler import assemble_scheduling_from_directory
from packages.ingestion.models import SchedulingInput


def test_end_to_end_csv_directory_to_scheduling_input(tmp_path):
    (tmp_path / "machines.csv").write_text(
        "machine_code\nM-01\nM-02\n",
        encoding="utf-8",
    )
    (tmp_path / "outages.csv").write_text(
        "machine_code,downtime_start,downtime_end\nM-01,25,35\n",
        encoding="utf-8",
    )
    (tmp_path / "jobs.csv").write_text(
        "job_id,release_time,due_date,deadline,job_priority,return_duration\n"
        "J-01,0,40,60,2.5,\n"
        "J-02,10,70,,1.0,5\n",
        encoding="utf-8",
    )
    (tmp_path / "operations.csv").write_text(
        "job_id,operation_id\n"
        "J-01,OP-01\n"
        "J-01,OP-02\n"
        "J-02,OP-01\n",
        encoding="utf-8",
    )
    (tmp_path / "choices.csv").write_text(
        "job_id,operation_id,eligible_machine,processing_time\n"
        "J-01,OP-01,M-01,15\n"
        "J-01,OP-01,M-02,20\n"
        "J-01,OP-02,M-02,10\n"
        "J-02,OP-01,M-01,12\n",
        encoding="utf-8",
    )
    (tmp_path / "frozen.csv").write_text(
        "job_id,operation_id,machine_code,frozen_start,frozen_end\n"
        "J-01,OP-01,M-01,0,15\n",
        encoding="utf-8",
    )

    scheduling_input = assemble_scheduling_from_directory(
        tmp_path,
        horizon=120,
        objective="minimize_makespan",
    )

    assert isinstance(scheduling_input, SchedulingInput)
    assert scheduling_input.horizon == 120
    assert scheduling_input.objective == "minimize_makespan"
    assert len(scheduling_input.machines) == 2
    assert scheduling_input.machines[0].outages[0].start == 25
    assert len(scheduling_input.jobs) == 2
    assert len(scheduling_input.jobs[0].operations) == 2
    assert len(scheduling_input.jobs[0].operations[0].choices) == 2
    assert len(scheduling_input.frozen) == 1
    assert scheduling_input.frozen[0].operation == "J-01:OP-01"
