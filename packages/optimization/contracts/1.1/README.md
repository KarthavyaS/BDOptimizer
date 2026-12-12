# BDOptimizer planning contract 1.1

Engine 0.2.0 adds an optional request envelope. Existing 1.0 JSON requests keep the same API and result shape. For a 1.1 request, put an ordinary 1.0 object under `problem`. The outer `objectives` list determines priorities, overriding the nested scheduling objective. All goals minimize nonnegative integers. No user code or expressions are evaluated.

| File | Use |
| --- | --- |
| planning-spec.schema.json | Validate the envelope, supported goals and rule types. Also run engine validation for references, times and numeric limits. |
| analysis.schema.json | Validate serialized 1.1 solver reports. Invalid inputs still raise Python errors or produce the CLI's short INVALID_INPUT object. |
| registry.json | Read-only list of metrics, units, rule families and relaxation eligibility. |
| pareto.request.json | Enumerate the four trade-offs between paying for shipping and leaving demand unserved. |
| repair.request.json | Identify two conflicting limits and price permitted repairs. |
| resources.request.json | Schedule work around downtime, material arrival, worker absence and a required setup. |

Each example includes a recorded response. Tied plans, run times and solver messages can vary.

## Python

From the engine root, after `uv sync --locked`, run the following with the project interpreter.

```python
from bdoptimizer import OptimizationEngine, measure

engine = OptimizationEngine()
request = engine.load("contracts/1.1/resources.request.json")
report = engine.solve(request, time_limit_seconds=10, seed=0)
for solution in report.solutions:
    metrics, setups, increases = measure(request, solution.plan)
    assert metrics == solution.metrics
    print(metrics, setups)
print(report.model_dump_json(indent=2))
```

For in-memory requests call `PlanningSpec.model_validate(data)`. Omit the solver or pass `cp_sat` for 1.1. The default search budget is 30 seconds and the default seed is 0. Each call uses one worker. Model construction, searching, diagnosis and repair draw from one monotonic deadline. Each native call receives the remaining budget. Compilation and validation can extend elapsed time beyond that deadline.

## Objective registry

| Base problem | Names | Meaning |
| --- | --- | --- |
| allocation | total_cost, shipping_cost, shortage_units | Shipping plus shortage penalties, shipping alone, total unserved units |
| inventory | total_cost, holding_cost, orders, closing_units | Purchase plus setup and holding, holding alone, number of positive item-period orders, sum of closing balances over all periods |
| scheduling | makespan, weighted_tardiness, late_jobs, completion_sum, setup_minutes | Latest resource release, weighted delivery tardiness, count of late deliveries, sum of final operation ends, total required changeover time |
| routing | travel_minutes, vehicles_used | Driving time including returns, number of nonempty routes |

Use `mode: "lexicographic"` (default) to minimize each distinct listed objective in order. Only a proven optimum can become an equality in the next pass. A timeout with an incumbent returns FEASIBLE. Read `tiers` to see which priorities have proofs. The bound of a later tier is conditional on the proven earlier equalities.

Use `mode: "pareto"` with two different goals. Each pass solves both priorities to optimality, saves one plan for the resulting vector and tightens the second goal by at least one unit. Equal objective vectors are represented once. The frontier is complete only at exhaustion or a zero second objective. Optional `max_points` can stop early. A partial frontier has FEASIBLE status when it contains proven points, or UNKNOWN if none were proved. No unproven point is emitted.

## Constraint registry

Each entry in `constraints` must have a unique `id` and one supported `type`. Model-specific constraints embedded in the 1.0 problem remain mandatory.

- **metric_limit** applies to any metric of the selected family, even if it is not in the objective list. The value must be at most `maximum`. Only these added limits can be priced for repair.
- **changeover** applies to an ordered pair of operation IDs on a named eligible machine. If `before` is the immediate predecessor of `after`, reserve `minutes` in one uninterrupted window between them. Unlisted and reverse transitions default to zero. The setup avoids machine outages. The checker reconstructs the earliest valid setup window. Setups reserve only the machine. There is no initial setup or extra setup labor.
- **workforce** applies a renewable pool to scheduled operations. Each usage entry has an operation ID and integer units needed throughout the operation. Absences reserve part of that pool on half-open intervals. Multiple pools can apply. This is pooled capacity, without individual staff rostering.
- **material** starts with `initial` units. Receipts add units at their recorded minute. Every usage withdraws units at the operation start. Same-minute receipts are available before consumption. No negative stock is permitted. This is a consumable balance with no shelf life or substitutions.

Time is integer minutes from a common origin. Costs use minor currency units. Registry entries are defined in source and allowlisted. Adding a rule requires updating its typed definition, model compiler and independent checker.

## Conflict and repair semantics

On proven infeasibility, `solutions` stays empty. The deletion filter removes any added rule whose removal still leaves the model infeasible. The remaining rule IDs are sufficient relative to the fixed base. `irreducible` means no individual retained rule can be removed while preserving infeasibility. It does not establish smallest cardinality. A timeout may leave a larger set. `base_infeasible` means the base alone was proved infeasible. For linear base problems, `base_rows` can contain a sufficient solver conflict relative to the variable domains. It need not be irreducible. Other base problems may include diagnostic details where computable.

To request a proposal, set `propose_relaxation` to true and give at least one metric limit a `relaxation` object with positive `max_increase` and `cost_per_unit`. After proving infeasibility, the engine separately minimizes the sum of positive excesses times their prices. All unpriced and base restrictions stay fixed. Only `repair_status: "OPTIMAL"` proves minimum penalty. No secondary tie-break is promised. The proposal is checked against the authorized increases. It does not satisfy the original request. Review requested changes, adjust the approved specification explicitly and solve again before using a repaired plan.

In the repair example, shipping three units costs 60 against a cap of 20. Raising the cap by 40 costs 40 penalty units. Permitting two unsupplied units costs 60 penalty units. The chosen increase is 40. The original status stays INFEASIBLE and the candidate appears only in `repair`.

## Result interpretation

- Use `status`, `complete`, `solutions` and per-candidate `tiers` together. For an infeasible request, complete means the original decision was resolved. Check `repair_status` and `conflict.irreducible` separately.
- Every solution carries the base plan, all recomputed metrics, reconstructed setups, tier bounds and a checked flag. A failed consistency check suppresses normal plans.
- `lower_bounds` lists static scheduling bounds. The engine combines the earliest eligible finish of each operation chain, outages, total work, machine-specific compulsory work and work due before common cutoffs. For a cutoff, residual processing time bounds total tardiness because each job is sequential. Weights are at least one. These bounds may be loose.
- Preserve the normalized input hash, original JSON, options and result together. No approval, persistence or external execution is performed by the library.
