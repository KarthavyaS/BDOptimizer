# Planning 1.4

Use the **planning-spec** schema for requests, **solve-options** for separate execution settings and **optimization-result** for replies. The **certificate** schema describes replay output. Each of schedule, delivery, inventory and robust has a request, response and certificate file. Select the task with `schema_version` set to `"1.4"` and the corresponding `task`. Times, costs, loads and coordinates use integer units. Keep the same units throughout a request. Runtime validation also checks cross-references, dimensions and feasible ranges.

## Scheduling

`quality_schedule` wraps a 1.0 scheduling request in `problem`. The automatic rule selects exact CP-SAT through 120 operations and hybrid search above that. Use `method` to force `exact` or `hybrid`. A supplied `warm_start` must be a complete valid schedule. Hybrid search combines dispatch, randomized priority orders, crossover, mutation, job reinsertion and bounded CP-SAT repair. The available time determines which steps run. `trials` defaults to 12. Set `window` to zero to disable window repair. Defaults are 120 minutes and a cap of 96 movable operations. Check the trace for actual attempts and incumbent costs.

For weighted tardiness the lower bound can include a price certificate. Let p be a job's minimum processing time. Distribute its lateness penalty over its first p minutes of processing. For each of these minutes, completion cannot precede either the end of that minute or release plus p. Charge a nonnegative capacity price per minute and allow each minute to choose its cheapest eligible time bucket independently. Subtract the total price of available machine minutes net of outages. This subtraction covers at least what any feasible schedule paid in capacity prices. Allow an unlimited free tail after the last priced bucket. These relaxations give a lower bound. The engine searches for prices in floating point, replays the chosen prices in integer thousandths and rounds the resulting bound up to integral objective units. Replay checks this calculation against the original request.

## Delivery

`delivery` minimizes distance with one depot, identical vehicles, at most one trip per vehicle and mandatory unsplit demand. Supply `depot` as [x, y], positive `vehicles` and `capacity`, and 1–3,000 unique stops with id, x, y and positive demand. Each route lists stop IDs, with depot departure and return implicit. Each Euclidean edge is rounded to the nearest integer before summing. Use Planning 1.3 pickup_delivery for time-dependent trips and paired pickups.

Automatic selection uses exact subset partitioning through 11 stops, guided local search through 400 and a geometric sweep for larger requests. If the sweep fails, automatic selection can try guided search through 1,000 stops. Methods can also be selected explicitly. Distance bounds use a spanning tree and degree requirements. The distance matrix grows quadratically. A failed heuristic can return UNKNOWN even when a feasible plan exists.

## Inventory

`stochastic_stock` takes a Planning 1.3 stock network, a positive `reveal` period count and at least two paths. Each path supplies an id, positive integer weight and complete demand indexed by location, product and period. Each scenario replaces network demand. All paths must agree with network demand for the first reveal minus one periods. Orders and shipments are identical for the first reveal periods. Full path information becomes available after those commitments. The returned policy contains one plan and cost per path.

For `expected`, divide both the objective and its bound by `evidence.denominator` (sum of scenario weights) to get expected cost units. The inventory example reports 60 divided by 4, or 15. For `worst_case` the objective is the largest path cost and the denominator is one. Only supplied scenarios are considered.

## Verification

Use a plan only when `checked` is true and status is FEASIBLE or OPTIMAL. UNKNOWN is inconclusive. An optimal result must have matching objective and lower bound. Evidence includes absolute gap and relative gap, computed as (objective − bound) / max(1, objective). A gap is an upper bound on possible improvement relative to the incumbent. It does not estimate the true optimum.

Replay binds the result to the normalized input hash, validates the plan, reconstructs the objective and checks gap consistency. It recomputes hybrid scheduling and heuristic delivery bounds. It also attempts exhaustive checks on small schedules and routes of at most eight stops within the supplied state budget. The default is 100,000 states. Zero disables enumeration. Verification of feasibility alone does not establish optimality. Inspect the certificate's `optimality` field for verified, suboptimal or unverified. General inventory and large exact solver proofs are outside the independent enumerator.
