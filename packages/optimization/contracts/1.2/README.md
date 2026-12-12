# BDOptimizer Planning 1.2

Engine 0.3.0 accepts 1.0 problems, 1.1 policies and this additive 1.2 task envelope. The schemas here cover 1.2. Start with a matching .request.json and .response.json pair. Each example response came from a local solve. Time, ordering and equally good decisions may vary.

## Calling the engine

From the engine directory with Python 3.13 and uv installed, run the following commands.

```powershell
uv sync --locked
uv run --locked python -m bdoptimizer examples/v03/recovery.json --seconds 15 --seed 0
```

```python
from bdoptimizer import OptimizationEngine, StaffedPlan, verify_search

engine = OptimizationEngine()
request = engine.load("examples/v03/crew.json")
result = engine.solve(request, time_limit_seconds=15, seed=0)
if result.checked:
    score, changes = verify_search(request, StaffedPlan.model_validate(result.plan))
    print(score, changes)
else:
    print(result.status, result.reason)
```

Use the planning-spec schema for shape checks. Run the engine validator for references, row lengths, ordering, integer safety and task-specific rules. JSON numbers for decisions and costs must be integers. Use a consistent currency scale for all costs in one task. IDs are case sensitive. Methods are chosen inside the request. The 1.2 options object can be unpacked into solve. Omit the legacy solver override.

All tasks share a time budget across phases. Model construction, backend startup and verification can cause wall time to exceed it. The input hash covers the validated model including defaults. Keep the original input, seed, time budget and environment for replay.

| Status | Interpretation |
| --- | --- |
| OPTIMAL | A scalar optimum was proved, the frontier was exhausted, or all sensitivity cases were resolved with an optimal base |
| FEASIBLE | A checked incumbent, a partial set of certified frontier points or an incomplete comparison |
| INFEASIBLE | The problem or sensitivity baseline was proved impossible |
| UNKNOWN | No checked result was obtained in the budget |
| VALIDATION_FAILED or SOLVER_ERROR | Do not use the result for decisions |

Success includes a plan and checked=true. Other outcomes have plan=null. An objective or bound can be null for reports without a scalar objective. A matching primary bound alone does not prove the minimum number of changes. Invalid requests raise a validation exception in Python or exit the CLI with code 2.

## schedule_search

Wrap a 1.0 scheduling problem and optional 1.1 constraints. The scheduling objective is weighted_tardiness or makespan. All rules are hard. Use a separate 1.1 request for priced metric repair. Times are integer minutes from a shared origin. Intervals include the start and exclude the end.

| Method | Behavior |
| --- | --- |
| exact | Optimize the complete CP-SAT model under the budget |
| lns | Reopen a random subset. Keep machine choices and relative machine order elsewhere, allowing retiming |
| alns | Choose random, machine, nearby or late operations. Retain the timestamps outside each neighborhood. Reward improvements and widen after three unsuccessful attempts |
| rolling | Reoptimize operations starting in each window and lookahead. Commit the elapsed prefix, preserve future work beyond the window, and advance by window minutes |

A checked prior schedule or a dispatch schedule seeds search when feasible. Otherwise a full search builds an incumbent. A global proof can terminate the search early. Restricted solves contribute feasible incumbents only. Each trace entry reports move, profile, local status, scores and whether a restriction was active. Scores are pairs of primary cost and count of changed operation assignments. A primary improvement always outranks stability.

Set iterations and neighborhood for LNS or ALNS. ALNS uses exponential widening from the initial size. Rolling search uses window and optional lookahead. It retains the full feasibility model in memory and requires a feasible full-horizon plan. To handle new information, resubmit the updated problem with previous equal to the returned plan and now set to the event time. Include completed work, original history and all future availability in the new problem. An operation already started stays on its machine through completion. A conflicting new outage can make recovery infeasible. Work starting exactly at now can move. The stability measure counts changes in operation start, end or machine, excluding new jobs and employee-only reassignments.

Employee shifts describe availability. Each need specifies kind, target, skill and count. An operation target uses its ID. A setup target uses its changeover rule ID. If the transition occurs, reserve staff for the entire contiguous setup. Each duty must fit a single shift. The worker must have the skill, receive rest between duties and stay within max_minutes over the horizon. One employee cannot cover two simultaneous skill slots. This does not generate shifts or enforce local labor codes. Pooled workforce rules are independent of named workers.

Use profile=auto for per-instance tuning. Short single-worker trials compare default CP-SAT settings and linearization levels zero and two. A global proof ends tuning immediately. The best available score selects the profile for subsequent search. No settings are learned across requests.

## network_inventory

Each node has an initial quantity, pre-consumption storage capacity, periodic demand array, regular purchase limit and unit price. All nodes have equal period counts. Each directed link has a positive lead time in periods, a per-period capacity and a unit transfer cost. Local orders arrive immediately. Inbound receipts and purchases must fit before local demand and dispatch. Late arrivals beyond the horizon are prohibited. Closing stock incurs holding cost every period. A positive emergency_price explicitly enables additional local purchasing within storage capacity. Output lists transfers by departure period and a ledger for each node. This model handles one interchangeable item per solve.

Choose cp_sat, highs or hybrid. Hybrid spends up to a quarter of the budget on CP-SAT. A checked cost caps the HiGHS integer model. Each candidate is replayed through a separate ledger and the best checked solution is retained.

## fleet

Use a 1.0 routing problem. Each custom depot supplies one vehicle ID and outbound and inbound travel arrays in stop order. Other vehicles retain the matrix depot. Optional eligible lists restrict service. A pair [A,B] requires the same vehicle to visit A strictly before B, including when travel and service take zero time. The minimized score adds activation_minutes per used vehicle to driving time. Activation is a cost equivalent and does not consume shift time. This is a static delivery model with one closed trip per vehicle and unsplit stops.

## facility

Each supply is [capacity, fixed opening cost]. Each client is [demand, unit cost from site 0, unit cost from site 1, ...]. All lanes are available and demand may split. The plan contains a binary opened vector and a site-by-client integer flows matrix in input order.

The milp method solves the entire integer model with HiGHS. The benders method solves a CP-SAT site-opening master with total capacity and a shipping lower bound. For at most 40 sites a nearest-open-site relaxation tightens the bound. A HiGHS transportation LP prices the chosen open sites. The engine checks integral flows and reconstructs a feasible dual cut in integer arithmetic. It rejects a primal-dual mismatch. A matching verified incumbent and global lower bound certify optimality. Decomposition is specific to this network structure.

## frontier

Supply a 1.1 policy in lexicographic mode with at least two distinct registered objectives. The order sets the traversal priority. Each fully proved point adds a disjunction requiring a strict improvement on at least one dimension. The result has one representative per objective vector. Reaching max_points or the time limit leaves complete=false until exhaustion is proved. The default point cap is 100. Repairs must be run separately.

## sensitivity

Supply a 1.0 problem and independently named changes. A path is an array of object keys and zero-based list indexes pointing to an existing integer. Each value replaces that parameter in a fresh copy of the base case. Every changed model is revalidated. Delta equals scenario optimum minus baseline optimum and is null unless both are proved. The report describes discrete what-if cases. It does not estimate derivatives or causal effects.
