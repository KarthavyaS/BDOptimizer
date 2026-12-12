import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random

import pytest

from bdoptimizer import LargeSchedule, OptimizationEngine, certify
from bdoptimizer.certification import Counter, timetables
from bdoptimizer.large import backlog_bound
from bdoptimizer.scheduling import Schedule
from benchmarks.industrial import generate, regressions

ROOT = Path(__file__).parents[1]
ENGINE = OptimizationEngine()


def fixture():
    return json.loads((ROOT / "examples/v04/schedule.json").read_text())


def test_window_releases_two_operations():
    d = fixture()
    d["trials"] = 1
    r = ENGINE.solve(LargeSchedule.model_validate(d))
    assert r.status == "OPTIMAL" and r.objective_value == 3
    assert r.evidence["policy_costs"] == {"ready": 5} and r.evidence["improved_windows"] == 1
    d["max_operations"] = 1
    p = LargeSchedule.model_validate(d)
    result = ENGINE.solve(p)
    assert result.status == "FEASIBLE" and result.objective_value == 5
    assert certify(p, result).optimality == "suboptimal"


def test_cache_and_corruption(tmp_path):
    db = tmp_path / "learn.sqlite"
    p = LargeSchedule.model_validate(fixture())
    first = ENGINE.solve(p, memory=db)
    second = ENGINE.solve(p, memory=db)
    assert first.evidence["cache"] == "miss" and second.evidence["cache"] == "hit"
    assert second.evidence["warm_cost"] == 3
    with sqlite3.connect(db) as handle:
        handle.execute("UPDATE incumbent SET plan='broken',cost=0")
        assert handle.execute("SELECT count(*) FROM performance").fetchone()[0] == 4
    handle.close()
    recovered = ENGINE.solve(p, memory=db)
    assert recovered.checked and recovered.evidence["cache"] == "rejected"
    assert ENGINE.solve(p, memory=db).evidence["cache"] == "hit"


def test_profile_learning_generalizes(tmp_path):
    p = generate(100, 9)
    p = LargeSchedule.model_validate({**p.model_dump(), "window": 0})
    db = tmp_path / "learning.db"
    first = ENGINE.solve(p, memory=db)
    scores = first.evidence["policy_costs"]
    assert scores
    changed = p.model_dump(mode="json")
    changed["problem"]["jobs"][0]["due"] += 1
    changed["trials"] = 1
    second = ENGINE.solve(LargeSchedule.model_validate(changed), memory=db)
    assert second.evidence["cache"] == "miss"
    assert scores[second.evidence["order"][0]] == min(scores.values())


def test_cache_concurrent_read_write(tmp_path):
    db = tmp_path / "shared.db"
    p = LargeSchedule.model_validate(fixture())
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: ENGINE.solve(p, memory=db), range(8)))
    assert all(r.checked and r.objective_value == 3 for r in results)
    assert ENGINE.solve(p, memory=db).evidence["cache"] == "hit"


def test_warm_start_and_unavailable_cache(tmp_path):
    p = LargeSchedule.model_validate(fixture())
    r = ENGINE.solve(p, memory=tmp_path / "missing" / "store.db")
    assert r.evidence["cache"] == "unavailable" and r.checked
    d = fixture()
    d["warm_start"] = r.plan
    result = ENGINE.solve(LargeSchedule.model_validate(d))
    assert result.evidence["warm_cost"] == 3
    d["warm_start"]["assignments"].pop()
    with pytest.raises(ValueError):
        ENGINE.solve(LargeSchedule.model_validate(d))
    with pytest.raises(ValueError):
        ENGINE.solve(ENGINE.load(ROOT / "examples/v04/stock.json"), memory=tmp_path / "no.db")


def test_outage_frozen_and_no_false_infeasible():
    d = fixture()
    d["problem"]["frozen"] = [{"operation": "B", "machine": "M", "start": 2, "end": 5}]
    d["problem"]["machines"][0]["outages"] = [{"start": 0, "end": 2}]
    p = LargeSchedule.model_validate(d)
    r = ENGINE.solve(p)
    assert r.checked and r.objective_value == 5
    assert certify(p, r).optimality == "verified"
    d["problem"]["machines"][0]["outages"][0]["end"] = 3
    assert ENGINE.solve(LargeSchedule.model_validate(d)).status == "UNKNOWN"


def test_backlog_bound_on_exhaustive_schedules():
    rng = Random(211)
    for _ in range(25):
        d = fixture()
        d["problem"].update(horizon=8, objective="weighted_tardiness")
        for job in d["problem"]["jobs"]:
            job.update(
                release=rng.randrange(2),
                due=rng.randrange(5),
                weight=rng.randint(1, 5),
                return_minutes=rng.randrange(2),
            )
        p = LargeSchedule.model_validate(d)
        exact = min(timetables(p, Counter(10000)))
        result = ENGINE.solve(p)
        assert result.checked
        assert backlog_bound(p.problem) <= exact <= result.objective_value
        assert result.best_bound <= exact
        p.audit(Schedule.model_validate(result.plan))


def test_full_size_validation():
    p = generate(10000, 17, 2)
    req = LargeSchedule.model_validate({**p.model_dump(), "window": 0, "trials": 1})
    r = ENGINE.solve(req)
    assert r.checked and len(r.plan["assignments"]) == 10000
    assert certify(req, r).optimality == "unverified"


def test_regression_gate():
    rows = json.loads((ROOT / "benchmarks" / "industrial-baseline.json").read_text())["runs"]
    assert not regressions(rows, rows)
    bad = [dict(row) for row in rows]
    bad[0]["wall"] *= 2
    bad[1]["cost"] *= 2
    bad[2]["checked"] = False
    bad[3]["max_window_operations"] = 1000
    bad[4]["seed"] += 1
    bad[5]["hash"] = "unknown"
    issues = regressions(bad, rows)
    assert all(
        any(term in x for x in issues)
        for term in ("runtime", "quality", "unchecked", "window", "settings", "Workloads")
    )


def test_calendar_compression_preserves_earliest_slots():
    from bdoptimizer.large import first_gap, reserve

    rng = Random(84)
    blocks = []
    used = set()
    for _ in range(250):
        start = rng.randrange(500)
        length = rng.randint(3, 14)
        actual = first_gap(blocks, start, length)
        while any(t in used for t in range(start, start + length)):
            start += 1
        assert actual == start
        reserve(blocks, start, start + length, 3)
        used.update(range(start, start + length))
