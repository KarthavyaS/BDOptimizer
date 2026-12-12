import os
import sys
from pathlib import Path
from threading import Event

import pytest

from bdoptimizer import Busy, OptimizationEngine, SolvePool
from bdoptimizer.pool import resident_bytes

ROOT = Path(__file__).parents[1]
TASK = OptimizationEngine.load(ROOT / "examples/v05/delivery.json")


def test_refuse_excess_and_release_cancelled_slots():
    event = Event()
    with SolvePool(workers=1, waiting=0) as pool:
        # Occupy the thread so the test does not depend on worker startup time.
        blocker = pool.executor.submit(event.wait, 5)
        try:
            pending = pool.submit(TASK)
            with pytest.raises(Busy):
                pool.submit(TASK)
            assert pending.cancel()
            assert pool.submit(TASK).cancel()
        finally:
            event.set()
            blocker.result()


def test_timeout_and_slot_reuse():
    with SolvePool(workers=1, waiting=1) as pool:
        with pytest.raises(TimeoutError):
            pool.submit(TASK, deadline=1e-8).result()
        with pytest.raises(ValueError):
            pool.submit(TASK, seconds=0)
        with pytest.raises(ValueError):
            pool.submit(TASK, deadline=-1)
        r = pool.submit(TASK).result(timeout=70)
        assert r.checked and r.objective_value == 20
        if sys.platform in ("win32", "linux"):
            assert r.evidence["worker_peak_sample_bytes"] > 16 * 1024**2


@pytest.mark.skipif(sys.platform not in ("win32", "linux"), reason="requires RSS monitor")
def test_low_memory_stops_child():
    assert resident_bytes(os.getpid()) > 0
    with SolvePool(workers=1, rss_mb=1) as pool, pytest.raises(MemoryError):
        pool.submit(TASK).result(timeout=70)


def test_invalid_worker_count():
    with pytest.raises(ValueError):
        SolvePool(workers=0)
