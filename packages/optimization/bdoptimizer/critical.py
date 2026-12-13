"""Trace zero slack machine and job arcs backwards from expensive completions."""

from collections import defaultdict, deque


def critical_paths(p, plan):
    assigned = {a.operation: a for a in plan.assignments}
    ending = {(a.machine, a.end): a.operation for a in assigned.values()}
    previous = defaultdict(list)
    sinks = []
    for job in p.jobs:
        prior = None
        for op in job.operations:
            a = assigned[op.id]
            if prior and prior.end == a.start:
                previous[op.id].append(prior.operation)
            blocker = ending.get((a.machine, a.start))
            if blocker and blocker not in previous[op.id]:
                previous[op.id].append(blocker)
            prior = a
        last = assigned[job.operations[-1].id]
        impact = (
            last.end
            if p.objective == "makespan"
            else job.weight * max(0, last.end - job.due - job.return_minutes)
        )
        sinks.append((impact, last.operation))
    rank = {}
    peak = max(sinks)[0]
    for impact, op_id in sorted(sinks, reverse=True):
        if not impact or (p.objective == "makespan" and impact < peak):
            break
        todo = deque([op_id])
        while todo:
            op = todo.popleft()
            if op not in rank:
                rank[op] = len(rank)
                todo.extend(previous[op])
    return rank
