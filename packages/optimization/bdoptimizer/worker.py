"""Trusted shared-directory workers. One atomic claim per job, no remote code."""

import argparse
from pathlib import Path
from time import sleep
from uuid import uuid4

from pydantic import TypeAdapter

from .core import Contract, Options
from .engine import OptimizationEngine
from .models_v16 import DecomposedSchedule, Decomposition
from .pool import SolvePool
from .scheduling import Scheduling
from .selection import Selector, train_selector

REQUEST = TypeAdapter(Decomposition)


class Job(Contract):
    request: Decomposition
    options: Options


def publish(target: Path, data: str):
    temporary = target.with_name(uuid4().hex + ".tmp")
    temporary.write_text(data, encoding="utf8")
    temporary.replace(target)


def enqueue(folder: Path, request, seconds=30.0, seed=0):
    job = Job(
        request=REQUEST.validate_python(request),
        options=Options(time_limit_seconds=seconds, seed=seed),
    )
    key = uuid4().hex
    folder.mkdir(exist_ok=True, parents=True)
    publish(folder / (key + ".ready"), job.model_dump_json())
    return key


def read_claim(path):
    # Concurrent workers can briefly hold a Windows sharing lock or lose the claim.
    for delay in (0.01, 0.03, 0.09):
        try:
            return path.read_bytes()
        except (FileNotFoundError, PermissionError):
            sleep(delay)
    return path.read_bytes()


def run_one(folder: Path, pool: SolvePool, deadline=90.0):
    for source in sorted(folder.glob("*.ready")):
        claimed = source.with_suffix("." + uuid4().hex + ".running")
        try:
            source.rename(claimed)
        except FileNotFoundError:
            continue
        try:
            claim_data = read_claim(claimed)
        except FileNotFoundError:
            continue
        try:
            job = Job.model_validate_json(claim_data)
            result = pool.submit(
                job.request,
                seconds=job.options.time_limit_seconds,
                seed=job.options.seed,
                deadline=deadline,
            ).result()
            publish(source.with_suffix(".result.json"), result.model_dump_json())
        except Exception:
            try:
                claimed.rename(source.with_suffix(".failed"))
            except FileNotFoundError:
                pass
            raise
        claimed.rename(source.with_suffix(".done"))
        return source.stem
    return None


def fit(paths, target):
    problems = []
    for path in paths:
        req = OptimizationEngine.load(path)
        if isinstance(req, DecomposedSchedule):
            problems.append(req.problem)
        elif isinstance(req, Scheduling):
            problems.append(req)
        else:
            raise TypeError("Expected Planning 1.0 or 1.6 schedules")
    profile = train_selector(problems)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf8") as stream:
        stream.write(profile.model_dump_json(indent=2))


def main():
    ap = argparse.ArgumentParser()
    modes = ap.add_subparsers(dest="action", required=True)
    submit = modes.add_parser("submit")
    submit.add_argument("folder", type=Path)
    submit.add_argument("request", type=Path)
    submit.add_argument("--seconds", type=float, default=30.0)
    submit.add_argument("--seed", type=int, default=0)
    submit.add_argument("--selector", type=Path)
    work = modes.add_parser("work")
    work.add_argument("folder", type=Path)
    work.add_argument("--once", action="store_true")
    work.add_argument("--deadline", type=float, default=90)
    work.add_argument("--rss-mb", type=int, default=1024)
    train = modes.add_parser("train")
    train.add_argument("target", type=Path)
    train.add_argument("cases", nargs="+", type=Path)
    args = ap.parse_args()
    if args.action == "train":
        fit(args.cases, args.target)
    elif args.action == "submit":
        p = OptimizationEngine.load(args.request)
        if args.selector:
            if not isinstance(p, DecomposedSchedule):
                raise ValueError("Selectors require schedules")
            p = p.model_copy(
                update={
                    "method": "adaptive",
                    "selector": Selector.model_validate_json(args.selector.read_bytes()),
                }
            )
        print(enqueue(args.folder, p, args.seconds, args.seed))
    else:
        args.folder.mkdir(parents=True, exist_ok=True)
        with SolvePool(workers=1, waiting=0, rss_mb=args.rss_mb) as pool:
            while True:
                try:
                    key = run_one(args.folder, pool, args.deadline)
                except Exception as exc:
                    if args.once:
                        raise
                    print("Job failed", type(exc).__name__, flush=True)
                    sleep(1)
                    continue
                if key:
                    print(key, flush=True)
                if args.once:
                    return
                if key is None:
                    sleep(1)


if __name__ == "__main__":
    main()
