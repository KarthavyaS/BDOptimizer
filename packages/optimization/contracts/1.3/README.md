

# BDOptimizer Planning 1.3

Engine 0.4.0 accepts previous planning versions and five new tasks. This contract describes 1.3. Start with the six request, response and certificate triples in this directory. Use planning-spec.schema.json for structure, then the Python validator for cross-field rules, references, arithmetic limits and horizon consistency.

## Running and verifying

From the engine package root, install Python 3.13 and uv, then run the following.

```powershell
uv sync --locked
uv run --locked python -m bdoptimizer examples/v04/traffic.json
uv run --locked python -m bdoptimizer examples/v04/traffic.json --verify contracts/1.3/traffic.response.json
uv run --locked python -m bdoptimizer examples/v04/schedule.json --memory dispatch.sqlite
```

```python
from bdoptimizer import OptimizationEngine, certify
from pathlib import Path

engine = OptimizationEngine()
request = engine.load("examples/v04/expected.json")
response = engine.solve(request, time_limit_seconds=15, seed=0)
if response.checked:
    Path("result.json").write_text(response.model_dump_json(indent=2), encoding="utf8")
    certificate = certify(request, response, limit=100000)
    print(certificate.optimality, certificate.exact_minimum)
else:
    print(response.status, response.reason)
```

Time is expressed as integer minutes from a common origin unless the model uses inventory periods. Intervals include the start and exclude the end. Quantities and monetary coefficients use whole units, with a single cost scale per input. All objectives are minimized. CP-SAT is single-worker. A solve has a shared search budget, defaulting to 30 seconds. Validation, heuristic passes, database access, model creation and checking can extend actual runtime. The CLI accepts --seed and --seconds. The 1.3 tasks choose their own backend. The optional local database path is supplied by the caller outside the request JSON.

## Result semantics

| Field | Interpretation |
| --- | --- |
| status | OPTIMAL means a global bound matched a checked plan. FEASIBLE means a checked plan with no global proof |
| checked | Successful verification of decisions and scalar cost against the validated request |
| best_bound | A global lower bound, in the same scale as objective_value |
| plan | Typed decisions for the task, null on failure |
| evidence | Search details. For expected cost, use denominator to recover the exact rational amount |
| input_sha256 | Hash of the validated model serialized with defaults. Retain the original input and software version |

INFEASIBLE requires a proof. UNKNOWN can mean dispatch failed or time ran out. VALIDATION_FAILED and SOLVER_ERROR return no plan. Invalid input raises an exception in Python or exits the CLI with code 2. Successful solves exit with 0, infeasibility with 3 and other unsuccessful solves with 4.

The verifier accepts a checked 1.3 response and its original request. It replays feasibility and cost without calling the optimizer. It attempts independent exhaustive search for small problems, or recognizes a nonnegative objective of zero. The default cap is 100,000 states. Set --states 0 to skip enumeration. A state limit or structural size guard leaves optimality unverified. A cheaper solution yields suboptimal for a feasible incumbent. A contradiction of an asserted proof fails validation. A successful verification exit confirms replay, so inspect the optimality field before relying on a proof. This is a software check, with shared data contracts and some shared constraint checks. It is not third-party certification.

## large_schedule

Use the 1.0 scheduling model under problem. Each job has an ordered list of nonpreemptive operations, each with eligible machines and positive durations. Machines may have outages. Supply frozen assignments to preserve work, including its start and end. Deadlines are mandatory. Due dates drive soft weighted tardiness. The alternative objective is makespan.

Four priority rules order operations by readiness, due date, slack, or remaining work per unit weight. Each operation takes its earliest finishing feasible machine. trials selects one to four rules. A failed dispatch does not prove infeasibility. The best checked candidate is retained.

Set window to a positive width in minutes for bounded CP-SAT repairs. Each repair handles at most max_operations movable operations. The engine sizes smaller neighborhoods when many windows share a short budget. Operations spanning boundaries and excess operations remain fixed. A local solution can improve the incumbent without proving the full optimum. The input, calendars, fixed intervals and output still occupy memory proportional to the workload. The scale path supports base scheduling constraints. Use 1.2 schedule_search for named employees, setup crews and the broader scheduling rules.

warm_start accepts a complete schedule. The engine rejects invalid user hints. The optional --memory path enables a local SQLite database storing schedules as plaintext JSON and dispatch statistics. Use a separate database for each trusted data boundary. The exact problem hash controls plan reuse. Each cache hit must pass a fresh schedule check. Similar-sized problems with the same objective can reuse the ranking of dispatch rules. The ranking uses the historical average relative excess over the best checked cost. A database failure falls back to a fresh solve. The caller manages access and retention.

## pickup_delivery

Matrix node zero is the common depot. Request i in zero-based order uses pickup node 2i+1 and delivery node 2i+2. Each traffic band starts at its start minute, with the first band starting at zero. The band active at departure determines the directed travel time. Waiting at the depot and after service is allowed. A stop's earliest and latest bound the service start inclusively.

The same vehicle must pick up and deliver each request in that order during a single closed trip. Vehicle load increases at pickup and decreases at delivery. The trips field caps the number of closed trips per vehicle. The turnaround field sets the minutes between them. eligible restricts the vehicles for a request. Travel plus trip_cost per used trip is minimized. Waiting and service consume time without adding cost. This exact model grows quadratically in the number of stops per trip and linearly in the number of bands. It targets small fleets with known time bands.

## stock_network

Declare each SKU's storage volume in products. Every node needs one item row for every SKU and a common number of periods. Transfers on directed links have positive lead times and shared volume capacity per departure period. Purchases use the item-specific order_limit, price and lead, which may be zero. Initial stock, purchases and arriving transfers occupy shared storage before demand and dispatch. Closing units must meet item safety stock. Arrivals beyond the horizon are disallowed.

The plan reports purchases by order period, shipments by departure period and closing stock by node, SKU and period. The minimized cost includes purchases, shipping per unit and holding cost on each closing balance. The separate checker replays future receipts, physical volumes, mandatory sales and safety stock.

## roster

The horizon starts at midnight on day zero. Each day has 1,440 minutes. Employees provide availability, skills, minimum and maximum paid minutes, a regular allowance, a rate per minute and an overtime premium per additional minute. The optional avoid mapping charges a preference penalty per selected template. Shifts are generated from template starts within the day, optional days, duration and optional unpaid break offsets. A shift can cross midnight but must fit an availability interval.

Requirements specify skill, time interval and count. Simultaneous requirements add. An employee works one skill per shift and does not cover demand during breaks. The policy controls minimum rest, maximum consecutive working days, shift starts per day and paid minutes in rolling calendar-day windows. Daily shift counts and consecutive days use the start day. Rolling minutes count the actual overlap on each side of midnight. A template longer than break_after requires a pause of at least break_minutes. Its allowed break positions come from break_offsets. locked contains mandatory shifts. Costs combine paid time, overtime premiums and preferences.

Rules apply within the supplied horizon. No statutory rules, time zones, prior-period balances or cross-horizon entitlements are inferred. Configure the actual operating policy before use.

## recourse

Orders are chosen before the demand scenario is known. A common purchasing budget and per-item order limits apply. Each scenario then incurs rush cost per missing unit and excess cost per unused unit. Emergency coverage is unlimited. The reported scenario amounts include the first-stage purchase cost.

The expected criterion minimizes the integer numerator of the weighted mean. Divide objective_value and best_bound by evidence.denominator, the sum of positive scenario weights. The worst_case criterion minimizes the highest cost across the listed scenarios, with denominator one. It cannot protect against omitted demand patterns.

The direct method builds the full model. The benders method iteratively adds valid affine lower bounds on scenario adjustment costs. This decomposition relies on separable rush and surplus costs. It is specific to this procurement model.

The supplied expected example orders 2 units of A and 4 of B. Its expected cost is 124 / 5 = 24.8 and its highest cost is 68. The robust example orders 8 and 3, pays 42 in each scenario and reduces the maximum by 26.
