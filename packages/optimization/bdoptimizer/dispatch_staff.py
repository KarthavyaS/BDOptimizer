"""Construct a tentative schedule by filling gaps in worker and machine calendars."""

from collections import defaultdict
from typing import TYPE_CHECKING

from .crew import Duty
from .policy import Material
from .scheduling import Assignment, Schedule

if TYPE_CHECKING:
    from .search import Search


def staffed_dispatch(req: "Search"):
    p = req.problem
    busy = {m.id: [(w.start, w.end) for w in m.outages] for m in p.machines}
    used = defaultdict(int)
    calendars = defaultdict(list)
    skills = defaultdict(list)
    for n in req.needs:
        if n.count > len(req.employees):
            return None
        skills[n.target].extend([n.skill] * n.count)
    supply = defaultdict(list)
    consumed = defaultdict(int)
    for r in req.constraints:
        if isinstance(r, Material):
            for u in r.usage:
                supply[u.operation].append((r, u.units))
    duties = []
    assignments = []
    for j in sorted(p.jobs, key=lambda j: (j.deadline if j.deadline is not None else j.due, j.id)):
        ready = max(req.now, j.release)
        for op in j.operations:
            # Conservatively reserve material for all earlier dispatch decisions.
            for r, q in supply[op.id]:
                consumed[r.id] += q
                stock = r.initial
                for receipt in sorted(r.receipts, key=lambda x: x.at):
                    if stock >= consumed[r.id]:
                        break
                    stock += receipt.units
                    ready = max(ready, receipt.at)
                if stock < consumed[r.id]:
                    return None
            candidates = []
            starts = {ready}
            for w in req.employees:
                starts.update(s.start for s in w.shifts if s.start >= ready)
                starts.update(b + w.rest for _, b in calendars[w.id] if b + w.rest >= ready)
            workers = sorted(req.employees, key=lambda w: (len(w.skills), used[w.id], w.id))
            for c in op.choices:
                blocks = busy[c.machine]
                for a in sorted(starts | {b for _, b in blocks if b >= ready}):
                    end = a + c.duration
                    if end > p.horizon:
                        break
                    if any(a < y and end > x for x, y in blocks):
                        continue
                    team = {}
                    for skill in skills[op.id]:
                        for w in workers:
                            if (
                                w.id in team
                                or skill not in w.skills
                                or used[w.id] + c.duration > w.max_minutes
                            ):
                                continue
                            if not any(s.start <= a and s.end >= end for s in w.shifts):
                                continue
                            if any(a < y + w.rest and end + w.rest > x for x, y in calendars[w.id]):
                                continue
                            team[w.id] = skill
                            break
                        else:
                            break
                    if len(team) == len(skills[op.id]):
                        candidates.append((end, a, c.machine, team))
                        break
            if not candidates:
                return None
            ready, start, machine, team = min(candidates, key=lambda t: t[:3])
            busy[machine].append((start, ready))
            assignments.append(Assignment(operation=op.id, machine=machine, start=start, end=ready))
            for person, skill in team.items():
                used[person] += ready - start
                calendars[person].append((start, ready))
                duties.append(
                    Duty(
                        kind="operation",
                        target=op.id,
                        employee=person,
                        skill=skill,
                        start=start,
                        end=ready,
                    )
                )
    return Schedule(assignments=tuple(assignments)), tuple(duties)
