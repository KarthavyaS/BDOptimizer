# Planning 1.6

The request schema defines two opt-in tasks. Use the solve-options schema separately. The directory contains full requests, responses and replay certificates. Earlier schema versions retain their own request shapes and behavior. The Python entry point is OptimizationEngine.solve. Both tasks accept a seed and a soft time limit in seconds.

## decomposed_schedule

Set schema_version to "1.6" and put the existing Planning 1.0 scheduling request in problem. All timing data must use a common integral unit. Weighted tardiness accounts for return time. Makespan uses resource completion time.

| Field | Default | Behavior |
| --- | --- | --- |
| method | auto | Use logic-based Benders through 36 operations, then adaptive search. Explicit benders supports at most 120 operations. |
| max_iterations | 64 | Limit master assignments examined by Benders, between 1 and 1,000. |
| workers | 2 | Adaptive search can use one or two branches. Benders solves serially. |
| warm_start | null | A valid complete schedule to retain unless improved. |
| selector | null | An optional fitted ranking profile for adaptive search. |

### Lower bounds and decomposition

For horizons up to 256 and at most 16,000 combinations of alternative and horizon minute, a continuous relaxation assigns each operation a convex mixture of legal machine/start columns. Each column charges its exact occupied minutes, predecessor relationships constrain mean start and end times, and the last operation contributes weighted lateness or constrains a makespan variable. Frozen choices, outages and hard deadlines filter the domains. Nonnegative integer multipliers penalize capacity and precedence violations. The verifier minimizes the penalized cost separately per operation and subtracts priced capacity. The reported floating LP value is diagnostic. Only the integer calculation raises the bound.

The Benders master chooses one machine per operation and imposes chain and load bounds. The subproblem sequences that assignment. A proven infeasible assignment gets a no-good cut. A proven optimum creates a conditional lower bound for the matching assignment. Interrupted subproblems can supply feasible plans but never generate optimality cuts. Iteration and time limits can leave an open gap. For a master bound above the independent relaxations, replay solves the full CP-SAT model with a strict improvement constraint and requires infeasibility. This step is solver-backed and may time out.

Adaptive search reserves part of the budget for price refinement. If the gap exceeds 75% and budget and size permit, it tries 128 time buckets. For operation o in job j let p be the sum of minimum durations and d the operation's minimum duration. Its share of the job's penalty is d/p. Charge each occupied minute a time price times a machine factor. For each eligible machine and bucket, combine the duration times that price with the operation's share of a lower bound on the job's lateness. Respect minimum earlier and remaining work. The minimum across alternatives and buckets is conservative even when an operation spans buckets, since it cannot exceed the average of these charges on the actual machine. Subtract priced machine capacity net of outages. Nonnegative rates are searched by load balancing and replayed with scaled integer arithmetic. Inputs outside the safe vectorized range skip this enhancement.

The final dispatch uses these machine prices. Only a checked improvement can replace the incumbent. The bottleneck list orders up to ten machines by busy time divided by available time from zero to makespan. Utilization is descriptive. It does not quantify the gain from buying another machine.

## route_search

Use a complete Planning 1.4 delivery request with method auto as problem. This task accepts one depot, integral coordinates, identical vehicles, unsplit demand and 1–400 stops. It minimizes the sum of individually rounded Euclidean edges. For larger instances use Planning 1.4 delivery directly.

Through 11 customers, each branch-and-price node solves a restricted route LP, prices missing feasible subsets and branches on including or excluding a column. A complete dynamic-programming catalog retains the cheapest depot tour per subset. The node bound uses integer reward repair over all remaining routes, including columns absent from the restricted LP. Artificial columns cannot enter a plan. Replay checks against a separate subset partition algorithm.

For 12–400 stops, the solver collects candidate trips during guided local search. CP-SAT recombines them subject to exact customer coverage and fleet constraints. It restarts from the best plan, varying penalties and route order. The pool is periodically reset to bound growth. The search can restrict the number of spare vehicles. Spanning-tree and degree bounds remain valid for the entire request. This method is heuristic.

## Verification

Check the task, input_sha256, checked flag and status. FEASIBLE and OPTIMAL contain plans. UNKNOWN does not prove infeasibility. Given plan cost U and lower bound L, absolute gap is U − L and relative gap is (U − L) / max(1,U). A published reference cost is never substituted for L.

Use verify_decomposition(request, result) or the CLI with --verify and a response JSON file. Verification reconstructs plan cost, checks bounds and status and may run an independent solver check. The 1.6 verifier uses --seconds for solver-backed checks. The certificate's states field counts legacy exhaustive enumeration states and is zero here. A successful replay can still report unverified optimality.
