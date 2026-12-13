"""Bounded, process-isolated execution for planning 1.4 through 1.6."""

import os
import subprocess
import sys
import sysconfig
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from time import monotonic

from pydantic import TypeAdapter

from .core import Options
from .decomposed import DecomposedResult
from .industrial import digest, require
from .models_v14 import Quality, QualityResult, verify_quality
from .models_v15 import Convergence, ConvergenceResult, verify_convergence
from .models_v16 import Decomposition, verify_decomposition

REQUEST = TypeAdapter(Quality | Convergence | Decomposition)


class Busy(RuntimeError):
    """All worker and waiting slots are occupied."""


def resident_bytes(pid: int):
    if sys.platform == "win32":
        import ctypes as ct
        from ctypes import wintypes as wt

        class Memory(ct.Structure):
            _fields_ = [
                ("cb", wt.DWORD),
                ("faults", wt.DWORD),
                ("peak", ct.c_size_t),
                ("working", ct.c_size_t),
                ("other", ct.c_size_t * 6),
            ]

        kernel = ct.WinDLL("kernel32")
        get = ct.WinDLL("psapi").GetProcessMemoryInfo
        kernel.OpenProcess.restype = wt.HANDLE
        kernel.CloseHandle.argtypes = [wt.HANDLE]
        get.argtypes = [wt.HANDLE, ct.POINTER(Memory), wt.DWORD]
        h = kernel.OpenProcess(0x410, False, pid)
        if not h:
            return None
        try:
            info = Memory()
            info.cb = ct.sizeof(info)
            return info.working if get(h, ct.byref(info), info.cb) else None
        finally:
            kernel.CloseHandle(h)
    if sys.platform.startswith("linux"):
        try:
            return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf(
                "SC_PAGE_SIZE"
            )
        except (OSError, IndexError, ValueError):
            return None
    return None


class SolvePool:
    """Each job has a queue-inclusive deadline and a sampled resident memory budget."""

    def __init__(self, workers=2, waiting=4, rss_mb=1024):
        if workers < 1 or waiting < 0 or rss_mb < 1:
            raise ValueError("Invalid pool limits")
        self.executor = ThreadPoolExecutor(max_workers=workers)
        self.slots = BoundedSemaphore(workers + waiting)
        self.limit = rss_mb * 1024**2

    def submit(
        self,
        request: Quality | Convergence | Decomposition,
        *,
        seconds: float = 30.0,
        seed: int = 0,
        deadline: float = 60,
    ):
        if not 0 < deadline <= 86400:
            raise ValueError("Invalid deadline")
        if not self.slots.acquire(False):
            raise Busy("Optimizer at capacity")
        try:
            end = monotonic() + deadline
            validated = REQUEST.validate_python(request)
            options = Options(time_limit_seconds=seconds, seed=seed)
            future = self.executor.submit(self._solve, validated, options, end)
        except BaseException:
            self.slots.release()
            raise
        future.add_done_callback(lambda _f: self.slots.release())
        return future

    def _solve(self, p, opts, end):
        if monotonic() >= end:
            raise TimeoutError("Deadline expired before execution")
        env = {
            **os.environ,
            "OMP_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
        }
        peak = 0
        with TemporaryDirectory(prefix="bdopt-") as folder:
            root = Path(folder)
            source = root / "input.json"
            output = root / "output.json"
            source.write_text(p.model_dump_json(), encoding="utf8")
            # Windows venv python.exe can be a redirector. Watch the actual
            # interpreter PID so memory accounting and kill reach the solver.
            exe = sys.executable
            if sys.platform == "win32":
                exe = getattr(sys, "_base_executable", sys.executable)
            env["PYTHONPATH"] = os.pathsep.join(
                [
                    str(Path(__file__).resolve().parent.parent),
                    sysconfig.get_path("purelib"),
                    sysconfig.get_path("platlib"),
                ]
            )
            args = [
                exe,
                "-P",
                "-s",
                "-m",
                "bdoptimizer",
                str(source),
                "--seconds",
                str(opts.time_limit_seconds),
                "--seed",
                str(opts.seed),
            ]
            with output.open("wb") as stream:
                child = subprocess.Popen(
                    args,
                    stdout=stream,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    cwd=root,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    while child.poll() is None:
                        left = end - monotonic()
                        if left <= 0:
                            raise TimeoutError("Solver execution deadline reached")
                        resident = resident_bytes(child.pid)
                        if resident is not None:
                            peak = max(peak, resident)
                            if resident > self.limit:
                                raise MemoryError("Solver memory budget exceeded")
                        try:
                            child.wait(timeout=min(0.05, left))
                        except subprocess.TimeoutExpired:
                            continue
                finally:
                    if child.poll() is None:
                        child.kill()
                    child.wait()
            if child.returncode not in (0, 3, 4):
                raise RuntimeError(f"Optimizer worker exited with code {child.returncode}")
            response = {"1.4": QualityResult, "1.5": ConvergenceResult, "1.6": DecomposedResult}[
                p.schema_version
            ]
            result = response.model_validate_json(output.read_bytes())
            require(
                result.input_sha256 == digest(p) and result.task == p.task,
                "Wrong response from worker",
            )
            if result.checked:
                if isinstance(result, DecomposedResult):
                    verify_decomposition(p, result, max(1e-6, end - monotonic()))
                elif isinstance(result, ConvergenceResult):
                    verify_convergence(p, result, 0)
                else:
                    verify_quality(p, result, 0)
            if monotonic() > end:
                raise TimeoutError("Deadline exceeded during reply verification")
            result.evidence.update(
                worker_peak_sample_bytes=peak or None,
                rss_limit_bytes=self.limit,
                worker_pid=child.pid,
            )
            return result

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.executor.shutdown(wait=True, cancel_futures=True)
