
import pytest

from packages.ingestion.assembler import (
    assemble_machines,
    assemble_jobs
)

# MACHINE TESTS

def test_assemble_machines_with_outages():
    machine_rows = [
        {"machine_code": "M-01"},
        {"machine_code": "M-02"}
    ]

    outage_rows = [
        {
            "machine_code": "M-01",
            "downtime_start": "10",
            "downtime_end": "20"
        }
    ]

    machines = assemble_machines(machine_rows, outage_rows)

    assert len(machines) == 2
    assert machines[0].id == "M-01"
    assert len(machines[0].outages) == 1
    assert machines[0].outages[0].start == 10
    assert machines[0].outages[0].end == 20
    assert machines[1].outages == []

def test_reject_unknown_machine_in_outage():
    machine_rows = [
        {"machine_code": "M-01"}
    ]

    outage_rows = [
        {
            "machine_code": "M-99",
            "downtime_start": "10",
            "downtime_end": "20"
        }
    ]

    with pytest.raises(ValueError, match="Unknown machine_code"):
        assemble_machines(machine_rows, outage_rows)

def test_reject_duplicate_machine_ids():
    machine_rows = [
        {"machine_code": "M-01"},
        {"machine_code": "M-01"}
    ]

    with pytest.raises(ValueError, match="Duplicate machine_code"):
        assemble_machines(machine_rows, [])

# JOB AND OPERATION TESTS

def test_assemble_jobs_with_operations():
    job_rows = [
        {
            "job_id": "J-01",
            "release_time": "0",
            "due_date": "50",
            "deadline": "60",
            "job_priority": "2",
            "return_duration": ""
        },
        {
            "job_id": "J-02",
            "release_time": "",
            "due_date": "",
            "deadline": "",
            "job_priority": "",
            "return_duration": ""
        }
    ]

    operation_rows = [
        {"job_id": "J-01", "operation_id": "OP-01"},
        {"job_id": "J-01", "operation_id": "OP-02"},
        {"job_id": "J-02", "operation_id": "OP-01"}
    ]

    jobs = assemble_jobs(job_rows, operation_rows)

    assert len(jobs) == 2

    assert jobs[0].id == "J-01"
    assert jobs[0].release == 0
    assert jobs[0].due == 50
    assert jobs[0].deadline == 60
    assert jobs[0].weight == 2.0

    assert len(jobs[0].operations) == 2
    assert jobs[0].operations[0].id == "OP-01"
    assert jobs[0].operations[1].id == "OP-02"

    assert jobs[1].id == "J-02"
    assert jobs[1].release is None
    assert len(jobs[1].operations) == 1

def test_reject_operation_with_unknown_job():
    job_rows = [
        {"job_id": "J-01"}
    ]

    operation_rows = [
        {"job_id": "J-99", "operation_id": "OP-01"}
    ]

    with pytest.raises(ValueError, match="Unknown job_id"):
        assemble_jobs(job_rows, operation_rows)



from packages.ingestion.assembler import assemble_choices


# MACHINE CHOICE TESTS

def test_assemble_choices_for_operations():
    job_rows = [
        {"job_id": "J-01"}
    ]

    operation_rows = [
        {"job_id": "J-01", "operation_id": "OP-01"}
    ]

    machine_rows = [
        {"machine_code": "M-01"},
        {"machine_code": "M-02"}
    ]

    choice_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "eligible_machine": "M-01",
            "processing_time": "20"
        },
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "eligible_machine": "M-02",
            "processing_time": "15"
        }
    ]

    jobs = assemble_jobs(job_rows, operation_rows)

    assemble_choices(jobs, machine_rows, choice_rows)

    choices = jobs[0].operations[0].choices

    assert len(choices) == 2
    assert choices[0].machine == "M-01"
    assert choices[0].duration == 20
    assert choices[1].machine == "M-02"
    assert choices[1].duration == 15

def test_reject_choice_with_unknown_machine():
    jobs = assemble_jobs(
        [{"job_id": "J-01"}],
        [{"job_id": "J-01", "operation_id": "OP-01"}]
    )

    machine_rows = [{"machine_code": "M-01"}]

    choice_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "eligible_machine": "M-99",
            "processing_time": "20"
        }
    ]

    with pytest.raises(ValueError, match="Unknown machine"):
        assemble_choices(jobs, machine_rows, choice_rows)

def test_reject_choice_with_unknown_operation():
    jobs = assemble_jobs(
        [{"job_id": "J-01"}],
        [{"job_id": "J-01", "operation_id": "OP-01"}]
    )

    machine_rows = [{"machine_code": "M-01"}]

    choice_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-99",
            "eligible_machine": "M-01",
            "processing_time": "20"
        }
    ]

    with pytest.raises(ValueError, match="Unknown operation"):
        assemble_choices(jobs, machine_rows, choice_rows)


# FROZEN ASSIGNMENT & FULL SCHEDULING ASSEMBLER TESTS

from packages.ingestion.assembler import (
    assemble_frozen,
    assemble_scheduling_input,
    assemble_scheduling_from_directory,
)


def _sample_machines_and_jobs():
    machine_rows = [{"machine_code": "M-01"}, {"machine_code": "M-02"}]
    outage_rows = [{"machine_code": "M-01", "downtime_start": "40", "downtime_end": "50"}]
    machines = assemble_machines(machine_rows, outage_rows)

    job_rows = [
        {
            "job_id": "J-01",
            "release_time": "5",
            "due_date": "60",
            "deadline": "80",
            "job_priority": "2.0",
            "return_duration": "",
        }
    ]
    operation_rows = [
        {"job_id": "J-01", "operation_id": "OP-01"},
        {"job_id": "J-01", "operation_id": "OP-02"},
    ]
    jobs = assemble_jobs(job_rows, operation_rows)
    choice_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "eligible_machine": "M-01",
            "processing_time": "20",
        },
        {
            "job_id": "J-01",
            "operation_id": "OP-02",
            "eligible_machine": "M-02",
            "processing_time": "15",
        },
    ]
    assemble_choices(jobs, machine_rows, choice_rows)
    return machines, jobs


def test_assemble_frozen_valid():
    machines, jobs = _sample_machines_and_jobs()
    frozen_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "machine_code": "M-01",
            "frozen_start": "10",
            "frozen_end": "30",
        }
    ]

    frozen = assemble_frozen(jobs, machines, frozen_rows, horizon=100)

    assert len(frozen) == 1
    assert frozen[0].operation == "J-01:OP-01"
    assert frozen[0].machine == "M-01"
    assert frozen[0].start == 10
    assert frozen[0].end == 30


def test_reject_frozen_outage_overlap():
    machines, jobs = _sample_machines_and_jobs()
    frozen_rows = [
        {
            "job_id": "J-01",
            "operation_id": "OP-01",
            "machine_code": "M-01",
            "frozen_start": "30",
            "frozen_end": "50",
        }
    ]

    with pytest.raises(ValueError, match="overlaps outage"):
        assemble_frozen(jobs, machines, frozen_rows, horizon=100)


def test_reject_frozen_ineligible_machine_or_duration_mismatch():
    machines, jobs = _sample_machines_and_jobs()
    with pytest.raises(ValueError, match="not an eligible choice"):
        assemble_frozen(
            jobs,
            machines,
            [
                {
                    "job_id": "J-01",
                    "operation_id": "OP-01",
                    "machine_code": "M-02",
                    "frozen_start": "10",
                    "frozen_end": "30",
                }
            ],
        )

    with pytest.raises(ValueError, match="Frozen duration"):
        assemble_frozen(
            jobs,
            machines,
            [
                {
                    "job_id": "J-01",
                    "operation_id": "OP-01",
                    "machine_code": "M-01",
                    "frozen_start": "10",
                    "frozen_end": "25",
                }
            ],
        )


def test_reject_frozen_exceeds_horizon_or_deadline():
    machines, jobs = _sample_machines_and_jobs()
    with pytest.raises(ValueError, match="exceeds planning horizon"):
        assemble_frozen(
            jobs,
            machines,
            [
                {
                    "job_id": "J-01",
                    "operation_id": "OP-01",
                    "machine_code": "M-01",
                    "frozen_start": "85",
                    "frozen_end": "105",
                }
            ],
            horizon=100,
        )


def test_reject_unsupported_column_in_machines():
    with pytest.raises(ValueError, match="Unsupported columns"):
        assemble_machines(
            [{"machine_code": "M-01", "capacity": "100"}],
            [],
        )


def test_assemble_scheduling_input_complete():
    result = assemble_scheduling_input(
        machine_rows=[{"machine_code": "M-01"}],
        outage_rows=[{"machine_code": "M-01", "downtime_start": "30", "downtime_end": "40"}],
        job_rows=[
            {
                "job_id": "J-01",
                "release_time": "0",
                "due_date": "25",
                "deadline": "50",
                "job_priority": "3",
                "return_duration": "",
            }
        ],
        operation_rows=[{"job_id": "J-01", "operation_id": "OP-01"}],
        choice_rows=[
            {
                "job_id": "J-01",
                "operation_id": "OP-01",
                "eligible_machine": "M-01",
                "processing_time": "15",
            }
        ],
        frozen_rows=[
            {
                "job_id": "J-01",
                "operation_id": "OP-01",
                "machine_code": "M-01",
                "frozen_start": "5",
                "frozen_end": "20",
            }
        ],
        horizon=100,
        objective="weighted_tardiness",
    )

    assert result.problem_type == "scheduling"
    assert result.horizon == 100
    assert result.objective == "weighted_tardiness"
    assert len(result.machines) == 1
    assert len(result.jobs) == 1
    assert len(result.frozen) == 1
    assert result.frozen[0].operation == "J-01:OP-01"


def test_assemble_scheduling_rejects_missing_horizon_or_unsupported_objective():
    kwargs = dict(
        machine_rows=[{"machine_code": "M-01"}],
        job_rows=[{"job_id": "J-01"}],
        operation_rows=[{"job_id": "J-01", "operation_id": "OP-01"}],
        choice_rows=[
            {
                "job_id": "J-01",
                "operation_id": "OP-01",
                "eligible_machine": "M-01",
                "processing_time": "10",
            }
        ],
    )
    with pytest.raises(ValueError, match="horizon"):
        assemble_scheduling_input(**kwargs, horizon=0)

    with pytest.raises(ValueError, match="Unsupported scheduling objective"):
        assemble_scheduling_input(**kwargs, horizon=100, objective="minimize_cost")


def test_assemble_scheduling_from_directory_missing_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        assemble_scheduling_from_directory(tmp_path / "missing", horizon=100)


def test_assemble_jobs_handles_none_optional_values():
    jobs = assemble_jobs(
        [
            {
                "job_id": "J-01",
                "release_time": None,
                "due_date": None,
                "deadline": None,
                "job_priority": None,
                "return_duration": None,
            }
        ],
        [{"job_id": "J-01", "operation_id": "OP-01"}],
    )
    assert len(jobs) == 1
    assert jobs[0].release is None
    assert jobs[0].due is None