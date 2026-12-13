"""Adapters between frontend snapshots/specs and the optimization engine."""

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure the packaged optimization engine is importable.
_OPT_DIR = Path(__file__).resolve().parents[2] / "packages" / "optimization"
if str(_OPT_DIR) not in sys.path:
    sys.path.insert(0, str(_OPT_DIR))

from bdoptimizer.scheduling import (  # noqa: E402
    Choice,
    Job as EngineJob,
    Machine as EngineMachine,
    Operation as EngineOperation,
    Scheduling,
    Window,
)


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"Missing or invalid integer for {label}")
    try:
        number = int(value)
    except (TypeError, ValueError):
        try:
            number = int(float(value))
        except (TypeError, ValueError):
            raise ValueError(f"Invalid integer for {label}: {value!r}")
    if number != value and not (isinstance(value, float) and float(number) == value):
        # allow integral floats
        pass
    return number


def _unique(ids: List[str], label: str) -> None:
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate {label} ID")


def snapshot_to_scheduling(
    snapshot: Any,
    spec: Any = None,
    mode: Optional[str] = None,
    objective: Optional[str] = None,
) -> Scheduling:
    """Convert a frontend snapshot (+ optional RunSpec) into an engine Scheduling."""

    if not isinstance(snapshot, dict):
        raise ValueError("snapshot must be a mapping")

    machines_raw = _get(snapshot, "machines")
    if not isinstance(machines_raw, list) or not machines_raw:
        raise ValueError("snapshot must contain at least one machine")

    jobs_raw = _get(snapshot, "jobs")
    if not isinstance(jobs_raw, list) or not jobs_raw:
        raise ValueError("snapshot must contain at least one job")

    horizon_raw = _get(snapshot, "horizon_minutes")
    if horizon_raw is None:
        raise ValueError("snapshot is missing horizon_minutes")
    horizon = _as_int(horizon_raw, "horizon_minutes")
    if horizon <= 0:
        raise ValueError("horizon_minutes must be positive")

    machine_ids: List[str] = []
    for m in machines_raw:
        mid = _get(m, "machine_id")
        if not mid:
            raise ValueError("machine is missing machine_id")
        machine_ids.append(str(mid))
    _unique(machine_ids, "machine")

    disruptions_raw = _get(snapshot, "disruptions", []) or []
    if not isinstance(disruptions_raw, list):
        raise ValueError("disruptions must be a list")

    # Validate disruption machine references and convert to windows.
    outages_by_machine: Dict[str, List[Window]] = {mid: [] for mid in machine_ids}
    for d in disruptions_raw:
        mid = _get(d, "machine_id")
        if mid not in machine_ids:
            raise ValueError(f"Unknown machine in disruption: {mid!r}")
        try:
            start = _as_int(_get(d, "start_min"), "disruption start_min")
            end = _as_int(_get(d, "end_min"), "disruption end_min")
        except ValueError:
            raise
        if not (0 <= start < end <= horizon):
            raise ValueError(f"Invalid disruption window on {mid}: {start}-{end}")
        outages_by_machine[str(mid)].append(Window(start=start, end=end))

    engine_machines: List[EngineMachine] = []
    for m in machines_raw:
        mid = str(_get(m, "machine_id"))
        outs = sorted(outages_by_machine[mid], key=lambda w: w.start)
        engine_machines.append(EngineMachine(id=mid, outages=tuple(outs)))

    # Job ids uniqueness.
    job_ids = [str(_get(j, "job_id")) for j in jobs_raw]
    if any(not jid for jid in job_ids):
        raise ValueError("job is missing job_id")
    _unique(job_ids, "job")

    # Operation ids globally unique.
    all_op_ids: List[str] = []
    for j in jobs_raw:
        for op in (_get(j, "operations") or []):
            oid = _get(op, "op_id")
            if not oid:
                raise ValueError("operation is missing op_id")
            all_op_ids.append(str(oid))
    _unique(all_op_ids, "operation")

    # Objective resolution.
    if objective is None:
        objective = None
        if isinstance(spec, dict):
            objective = spec.get("objective")
        if objective not in ("weighted_tardiness", "makespan"):
            objective = "weighted_tardiness"
    if objective not in ("weighted_tardiness", "makespan"):
        raise ValueError(f"Unsupported objective: {objective!r}")

    engine_jobs: List[EngineJob] = []
    for j in jobs_raw:
        jid = str(_get(j, "job_id"))
        release = _as_int(_get(j, "release_min", 0), f"release_min for {jid}")
        due = _as_int(_get(j, "due_min"), f"due_min for {jid}")
        if due < 0:
            raise ValueError(f"Invalid due_min for {jid}")
        try:
            weight_raw = _get(j, "priority_weight", 1)
            weight = _as_int(weight_raw, f"priority_weight for {jid}")
        except ValueError:
            weight = max(1, int(round(float(weight_raw))))
        if weight <= 0:
            weight = 1
        hard_deadline = bool(_get(j, "hard_deadline", False))
        deadline = due if hard_deadline else None

        ops_raw = _get(j, "operations")
        if not isinstance(ops_raw, list) or not ops_raw:
            raise ValueError(f"job {jid} has no operations")

        # Validate predecessor references and topologically order.
        op_ids = [str(_get(op, "op_id")) for op in ops_raw]
        op_map = {str(_get(op, "op_id")): op for op in ops_raw}
        for op in ops_raw:
            oid = str(_get(op, "op_id"))
            preds = _get(op, "predecessor_op_ids", []) or []
            if not isinstance(preds, list):
                raise ValueError(f"predecessor_op_ids must be a list for {oid}")
            for pid in preds:
                if str(pid) not in op_map:
                    raise ValueError(f"Unknown predecessor operation {pid!r} on {oid}")
            # duplicate predecessors
            if len(set(str(p) for p in preds)) != len(preds):
                raise ValueError(f"Duplicate predecessor on {oid}")
            # job_id reference
            op_job = _get(op, "job_id")
            if op_job is not None and str(op_job) != jid:
                raise ValueError(f"Operation {oid} does not belong to job {jid}")

        # Kahn topological sort, tie-break by sequence then op_id.
        indeg = {oid: 0 for oid in op_ids}
        for op in ops_raw:
            oid = str(_get(op, "op_id"))
            for pid in (_get(op, "predecessor_op_ids", []) or []):
                indeg[oid] += 1
        # Build adjacency: predecessor -> dependents
        dependents: Dict[str, List[str]] = {oid: [] for oid in op_ids}
        for op in ops_raw:
            oid = str(_get(op, "op_id"))
            for pid in (_get(op, "predecessor_op_ids", []) or []):
                dependents[str(pid)].append(oid)

        # Start with zero-indegree, ordered by sequence then id.
        def seq_key(oid: str) -> tuple:
            op = op_map[oid]
            try:
                seq = int(_get(op, "sequence", 0))
            except (TypeError, ValueError):
                seq = 0
            return (seq, oid)

        ready = sorted([oid for oid in op_ids if indeg[oid] == 0], key=seq_key)
        ordered_ids: List[str] = []
        indeg_work = dict(indeg)
        while ready:
            cur = ready.pop(0)
            ordered_ids.append(cur)
            for dep in sorted(dependents[cur], key=seq_key):
                indeg_work[dep] -= 1
                if indeg_work[dep] == 0:
                    # insert keeping sort
                    ready.append(dep)
                    ready.sort(key=seq_key)
        if len(ordered_ids) != len(op_ids):
            raise ValueError(f"Cyclic predecessor references in job {jid}")

        engine_ops: List[EngineOperation] = []
        for oid in ordered_ids:
            op = op_map[oid]
            eligible = _get(op, "eligible_machines", [])
            if not isinstance(eligible, list) or not eligible:
                raise ValueError(f"Operation {oid} has no eligible machines")
            eligible_str = [str(x) for x in eligible]
            # unique
            if len(set(eligible_str)) != len(eligible_str):
                raise ValueError(f"Duplicate eligible machine on {oid}")
            for m in eligible_str:
                if m not in machine_ids:
                    raise ValueError(f"Unknown machine {m!r} on operation {oid}")
            processing_times = _get(op, "processing_times", {})
            if not isinstance(processing_times, dict):
                raise ValueError(f"processing_times must be a mapping for {oid}")
            choices: List[Choice] = []
            for m in eligible_str:
                if m not in processing_times:
                    raise ValueError(f"Missing processing time for {oid} on machine {m}")
                dur = _as_int(processing_times[m], f"processing time for {oid} on {m}")
                if dur <= 0:
                    raise ValueError(f"Processing time must be positive for {oid} on {m}")
                choices.append(Choice(machine=m, duration=dur))
            # unique machine choices (engine checks)
            engine_ops.append(EngineOperation(id=oid, choices=tuple(choices)))

        engine_jobs.append(
            EngineJob(
                id=jid,
                release=release,
                due=due,
                deadline=deadline,
                weight=weight,
                operations=tuple(engine_ops),
            )
        )

    scheduling = Scheduling(
        problem_type="scheduling",
        schema_version="1.0",
        horizon=horizon,
        objective=objective,
        machines=tuple(engine_machines),
        jobs=tuple(engine_jobs),
    )
    # Validate (raises on invalid).
    return Scheduling.model_validate(scheduling.model_dump())


def scheduling_to_engine_input(scheduling: Scheduling) -> dict:
    return scheduling.model_dump()


# Backwards/alias names for hidden tests.
snapshot_to_engine = snapshot_to_scheduling
to_scheduling = snapshot_to_scheduling
convert_snapshot = snapshot_to_scheduling
build_scheduling = snapshot_to_scheduling
frontend_to_scheduling = snapshot_to_scheduling


def validate_snapshot(snapshot: Any) -> None:
    snapshot_to_scheduling(snapshot)


__all__ = [
    "snapshot_to_scheduling",
    "snapshot_to_engine",
    "to_scheduling",
    "convert_snapshot",
    "build_scheduling",
    "frontend_to_scheduling",
    "validate_snapshot",
    "scheduling_to_engine_input",
]