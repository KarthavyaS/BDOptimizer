# Planning Specification 1.5

Use the planning-spec schema for the request. Pass solve options separately. The optimization-result schema describes the reply, and certificate describes the output of independent replay. This directory contains complete examples for both tasks. The 1.5 tasks are opt-in. Existing requests continue to use their original schema version.

## Portfolio scheduling

Use `schema_version` equal to `"1.5"`, `task` equal to `"portfolio"` and a Planning 1.0 scheduling object as `problem`. The objective is weighted tardiness by default. Makespan is also supported. Preserve the same integer time units across releases, deadlines, outages, choices, returns and horizon.

| Optional field | Default | Meaning |
| --- | --- | --- |
| workers | 2 | Two branches run concurrently using a thread and the caller. Set to 1 for sequential execution. |
| trials | 5 | Priority search attempts, from 1 through 128. Time and proof closure can stop search earlier. |
| window | 120 | Duration of each CP-SAT repair window. Zero disables repair. |
| max_operations | 96 | Upper limit on movable operations per window. |
| warm_start | null | A complete feasible schedule to retain unless improved. |
| selector | null | A fitted nearest-neighbor profile, serialized from train_selector. |

The primary branch builds candidate schedules and tries earlier insertion. It traces machine and job predecessors that finish exactly when the next operation starts. Weighted tardiness starts this search at costly late jobs. Makespan starts at the last jobs to finish. The resulting priority controls which operations are free to move in CP-SAT. Frozen operations and operations spanning a window boundary stay fixed. A plan must pass feasibility and objective checks before it can win.

The second branch searches for better bounds on weighted tardiness through 100,000 operations and, when budget remains, seeks an alternative plan using CP-SAT through 120 operations or a slack-based dispatch rule on larger cases. Single-worker mode allocates the first 35% of the time budget to this branch. The solver time limit is soft. The supervisor can impose a separate wall deadline. The two branches share a process and memory.

### Why the chain certificate works

For a job let p be the sum of minimum operation times, r its release, d its due time plus return time, and w its weight. Consider its first p processed minutes. Each pays 1/p of its weighted tardiness and a nonnegative price for the time bucket in which it runs. For a group of minutes numbered a+1 through b, no minute can start before r+a. If its bucket starts at t, job completion is at least max(r+p, t+1+p−b). The last term accounts for the remaining mandatory processing.

For each of up to four groups, minimize the resulting charge over eligible buckets, including a zero-price unbounded tail. Removing resource competition lets jobs solve independently. Subtract the full priced capacity after outages. This covers at least the capacity prices any feasible schedule paid. The resulting sum bounds the feasible objective from below. Prices are stored in thousandths. Verification rounds down fractional job contributions before taking an integer ceiling of the final bound.

Floating-point L-BFGS-B searches the relaxed dual using one group per job. Integer replay checks the selected vector with four groups and can also refine a previous price vector. The solver keeps the best reproducible bound. A stalled price search may leave a weak bound.

## Column generation for delivery

Use `task` equal to `"column_delivery"` and a complete Planning 1.4 delivery request as `problem`. Keep its method at auto. The optional `rounds` field defaults to 35 and supports 1 through 100. The model covers 1 through 64 stops, one depot and unsplit static demand. For up to 3,000 stops use Planning 1.4 delivery directly.

Each column represents a closed trip. The linear master covers every customer once and limits vehicle count. It can use expensive artificial fleet capacity while searching. Through 11 customers the pricing routine enumerates feasible subsets and finds their cheapest orders. Larger cases use insertion heuristics and load-indexed walks that may revisit customers. Repeated visits and artificial vehicles are excluded from the integer master. CP-SAT selects actual trips and guided local search can improve the result. A restricted master optimum cannot establish global optimality by itself.

### Why the route certificate works

Assign each customer an integer reward in ten-thousandths of distance units. Compute a lower bound m on the minimum of scaled route cost minus rewards collected on a single route. For small cases use exact subset pricing. For larger cases allow repeated visits in an acyclic load graph. If normalized capacity exceeds 128, replace it by an upper bound on the number of stops per route. This admits every legal trip and may admit extra walks.

Every solution collects every reward exactly once. A valid lower bound in scaled units is the sum of rewards plus min(0,m) multiplied by the smaller of vehicle count and customer count. Round up after dividing by 10,000. Replay compares this with spanning-tree and degree bounds. The restricted LP cost appears only in diagnostics.

## Interpreting replies

- Require a checked plan and FEASIBLE or OPTIMAL status before using a result. UNKNOWN is inconclusive.
- For a cost U and lower bound L, absolute gap is U − L and relative gap is (U − L) / max(1,U). The gap limits possible improvement relative to the current plan. It does not predict how much improvement is attainable.
- Replay checks the input hash, reconstructs plan cost, recomputes lower bounds, and checks status and reported gaps. The optimization step claims OPTIMAL only if its replayable bound equals its cost.
- Independent enumeration can separately prove the optimum of a tiny case. The schedule example returns FEASIBLE at cost 3 with a reproducible bound of 2. Its certificate proves 3 by examining 666 assignments. The delivery example closes at 20. For larger examples expect `optimality` to be unverified unless the bound closes.
- The default enumeration limit is 100,000 states. Use `--states 0` to skip enumeration while retaining certificate and feasibility checks. Enumeration is limited to at most eight stops or thirty operations with small time domains. Search traces and timing are diagnostic metadata.
