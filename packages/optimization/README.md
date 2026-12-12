

# BDOptimizer engine 0.4.0

Use the Python API or the JSON command line from this directory. The engine runs locally without an API server, database, model provider or GPU. It was tested with 64-bit Python 3.13.13, uv 0.11.7 and Windows. The package has its own project configuration and lockfile. A warning about an empty parent pyproject.toml is harmless when running from the engine directory.

## Industrial-scale optimization and reliability in 0.4.0

See [Planning 1.3](contracts/1.3/README.md) for the exact request and output semantics, [final scale measurements](benchmarks/industrial-final.json), the [original baseline](benchmarks/industrial-baseline.json) and [benchmark procedure](benchmarks/SOURCES.md). Versions 1.0 to 1.2 remain available.

| Task | What it solves | Example |
| --- | --- | --- |
| large_schedule | Dispatch and bounded CP-SAT window repair with optional schedule reuse and learned dispatch rankings | schedule |
| pickup_delivery | Paired loads, timed traffic bands, time windows and vehicle reuse | traffic |
| stock_network | Multiple products, storage and lane volume, order and transit delays and safety stock | stock |
| roster | Generated shifts, mandatory breaks, rest, skills, rolling limits, availability and overtime | roster |
| recourse | One purchase decision across all scenarios using direct or Benders optimization | expected and robust |

```powershell
uv sync --locked
uv run --locked python -m bdoptimizer examples/v04/schedule.json --memory dispatch.sqlite
uv run --locked python -m bdoptimizer examples/v04/traffic.json
uv run --locked python -m bdoptimizer examples/v04/roster.json
uv run --locked python -m bdoptimizer examples/v04/stock.json
uv run --locked python -m bdoptimizer examples/v04/expected.json
uv run --locked python -m bdoptimizer examples/v04/robust.json
uv run --locked python -m bdoptimizer examples/v04/traffic.json --verify contracts/1.3/traffic.response.json
uv run --locked python -m scripts.qualify_v04
```

The last command runs lint, type checking, tests with coverage and automated performance comparisons. It returns a failing exit code if a stage fails and writes the latest measurements to dist/performance.json. Use a consistent machine and avoid competing CPU loads for meaningful runtime comparisons. Rebuild the integration bundle with `uv run --locked python -m scripts.export_v04`. The example SQLite file contains schedule data. Keep it private and separate by tenant.

### Measured results

On Windows with Python 3.13.13, 160 tests passed with 95% statement coverage. All six 1.3 examples passed independent small-instance enumeration. The isolated wheel also solved the nine examples from 1.2 and representative 1.0 and 1.1 requests.

The final performance run covered six sequential cases plus a pair of concurrent 10,000-operation solves. All eight returned checked schedules. The objective is weighted late minutes. Times are measured per engine call for two different input seeds.

| Operations per solve | Execution | Seconds for seeds 17 and 43 | Movable operations per repair, peak | Global proofs |
| ---: | --- | --- | ---: | ---: |
| 10,000 | Sequential | 1.437 / 1.611 | 26 | 0 of 2 |
| 12,500 | Sequential | 2.128 / 2.047 | 22 | 0 of 2 |
| 20,000 | Sequential | 3.256 / 3.049 | 10 | 0 of 2 |
| 10,000 | Two processes | 1.391 / 1.417 | 27 | 0 of 2 |

During development, one combined run triggered six runtime regressions and an intermediate run triggered three. Calendar compression, filtering and budget-aware repair sizes brought all eight measurements within the original thresholds. All eight final objective values were within 0.05% of the original baseline. See the [benchmark procedure and historical reports](benchmarks/SOURCES.md). The benchmark uses synthetic scheduling data. No customer data or production load tests were available.

Inputs, calendars and output remain in memory. Each 20,000-operation case had 40 machines and three choices per operation. With seed 17, the final result cost 7,433,190 and the bound was 1,114,229. This wide gap limits claims about solution quality. The scale measurements apply to base scheduling. Named staffing, routing and inventory require their own scale tests.

## Scalability and optimization intelligence in 0.3.0

Start with [Planning 1.2](contracts/1.2/README.md), [benchmark definitions](benchmarks/SOURCES.md) and [measured runs](benchmarks/results.json). The new envelope uses a task field. Existing 1.0 and 1.1 inputs retain their previous semantics.

```powershell
uv sync --locked
uv run --locked python -m bdoptimizer examples/v03/crew.json
uv run --locked python -m bdoptimizer examples/v03/recovery.json
uv run --locked python -m bdoptimizer examples/v03/alns.json --seconds 15 --seed 0
uv run --locked python -m bdoptimizer examples/v03/rolling.json
uv run --locked python -m bdoptimizer examples/v03/network.json
uv run --locked python -m bdoptimizer examples/v03/fleet.json
uv run --locked python -m bdoptimizer examples/v03/facility.json
uv run --locked python -m bdoptimizer examples/v03/frontier.json
uv run --locked python -m bdoptimizer examples/v03/sensitivity.json
uv run --locked python -m scripts.export_v03
uv run --locked python -m pytest -q --cov=bdoptimizer
uv run --locked python -m benchmarks.qualify --seconds 15 --repeats 2 --output benchmarks/results.json
```

The examples cover named employees on operations and setups, frozen history after a breakdown, adaptive and rolling search, a two-tier inventory network, multiple depots, site location, a three-objective frontier and discrete sensitivity analysis. For regular large neighborhood search set method to lns. Use profile auto for per-instance solver tuning.

A staffing-aware dispatch heuristic fills machine and employee calendar gaps, reserving receipts conservatively. The independent checker screens each seed before use. If no seed passes, CP-SAT searches for a schedule. The engine never applies a schedule automatically.

## Verification results for 0.3.0

The Windows run used Python 3.13.13, OR-Tools 9.15.6755 and HiGHS 1.16.1. All 118 tests passed with 94% statement coverage. Ruff and Pyright passed. The wheel ran all nine 1.2 examples in an isolated import test.

Across 40 benchmark runs with a 15-second search budget per solve and seeds 0 and 1, all returned checked plans. There were 31 proofs and nine feasible results without proofs. The table gives the two observed objective values per method. Smaller values are better. Scheduling units are minutes for the published instances and weighted late minutes for synthetic work.

| Workload | Exact | LNS | ALNS |
| --- | --- | --- | --- |
| FT06 | 55 / 55 | 57 / 55 | 55 / 55 |
| LA01 | 666 / 666 | 748 / 703 | 666 / 666 |
| LA02 | 655 / 655 | 725 / 666 | 655 / 660 |
| Synthetic 500 operations | 0 / 0 | 2 / 0 | 0 / 26 |
| Staffed 100 operations | 0 / 0 | Unmeasured | 0 / 0 |

The direct integer solver and Benders decomposition matched all three published warehouse costs under both seeds. In the final run Benders generated 36 shipping cuts on CAP41. The nearest-open-site bound was tight on CAP61 and CAP74. The two synthetic instances have no published target. The staffed case reached zero in the construction heuristic, so its runtime measures construction and verification, without a CP-SAT search.

For a single production trial, start with exact on a small representative instance and record the best feasible plan and bound under a realistic time limit. Compare alternatives with the same budget across more seeds. The large synthetic case shows why a single good heuristic run is insufficient. The reported suite establishes local behavior only. Real demand distributions, sustained concurrency and operational sign-off remain untested.

## Advanced planning in 0.2.0

See [Planning 1.1](contracts/1.1/README.md) for the full contract, solver semantics and examples. Existing 1.0 requests and reports still work. The new optional 1.1 envelope selects CP-SAT for all four problem families. Advanced results have a list of checked solutions, per-priority evidence and a separate repair field.

```powershell
uv sync --locked
uv run --locked python -m bdoptimizer examples/advanced/resources.json
uv run --locked python -m bdoptimizer examples/advanced/pareto.json
uv run --locked python -m bdoptimizer examples/advanced/repair.json
uv run --locked python benchmarks/jobshop.py
```

The repair example intentionally exits with code 3. The original limits conflict. Its separately verified proposal changes only the explicitly priced spending limit. Rebuild the schemas and sample responses with `uv run python scripts/export_contract.py`.

## Planning 1.0 examples

On a fresh checkout, use `uv sync --locked` once. Run these commands from the directory containing this README.

```powershell
uv run --locked python -m bdoptimizer examples/allocation.json
uv run --locked python -m bdoptimizer examples/capacity.json --solver cp_sat
uv run --locked python -m bdoptimizer examples/inventory.json
uv run --locked python -m bdoptimizer examples/scheduling.json
uv run --locked python -m bdoptimizer examples/production_delivery.json
uv run --locked python -m bdoptimizer examples/routing.json --seconds 10 --seed 1
```

| Input | Expected minimum | What to check |
| --- | ---: | --- |
| allocation | 2,000 paise | W1 ships five units to B and W2 ships five to A. Greedy costs 5,500 paise. |
| capacity | 2,100 paise | Two products share a truck. Shipping costs 1,200 and one shortage costs 900. |
| inventory | 900 paise | Order eight in period zero. End stock is 0, 5, 1. |
| scheduling | 120 weighted minutes | After an hour of maintenance B must run before A. |
| production_delivery | 15 weighted minutes | Deliver B first. A is 15 minutes late. Earliest-due dispatch incurs 30. |
| routing | 70 driving minutes | V1 serves A then B. V2 serves C. Both return at minute 45. |

## Planning 1.0 Python integration

```python
from bdoptimizer import OptimizationEngine, check_allocation

engine = OptimizationEngine()
p = engine.load("examples/allocation.json")
result = engine.solve(p, time_limit_seconds=10, seed=0)
if result.status in {"OPTIMAL", "FEASIBLE"}:
    assert result.plan is not None
    assert check_allocation(p, result.plan, result.objective_value).passed
    print(result.model_dump_json(indent=2))
else:
    print(result.status, result.reason)
```

Use `Allocation.model_validate(data)`, `Scheduling.model_validate(data)`, `Inventory.model_validate(data)` or `Routing.model_validate(data)` for an in-memory mapping. Each model exposes `model_json_schema()`. Use the matching checker from the public package to inspect an edited plan. The caller must keep the original inputs for replay. An input hash alone cannot reconstruct them.

## Planning 1.0 input semantics

Use schema version `1.0`. Unknown fields, duplicate JSON keys, fractional counts, unknown references and unsupported solver selections fail explicitly. Identifiers are case sensitive and cannot contain whitespace. Each money model uses one three-letter currency label. Prices, penalties and budgets are nonnegative integers in that currency's minor units. The engine performs no exchange-rate conversion.

- **Allocation** uses permitted lanes only. Each supply or demand ID represents one product at one endpoint. Demand is mandatory unless a per-unit shortage penalty is explicit. Zero permits free shortages. Shipment cost plus shortage penalties is minimized. The shipping budget excludes penalties. A lane may consume an integer load per shipped unit from one shared pool. Unused supply is allowed.
- **Inventory** uses aligned periods across items. Orders in period t arrive in t plus the item's lead time. Orders arriving after the horizon are prohibited. Confirmed receipts and arriving orders enter before demand. The entire pre-consumption stock must fit shared storage, measured in identical item slots. Closing stock must meet safety stock. All demand is mandatory. Purchase and setup costs apply when ordering, holding costs apply to closing stock including the last period.
- **Scheduling** uses minutes relative to a common origin. Each listed job is a sequence of nonpreemptive operations. Choose exactly one machine per operation. Machine reservations and outages use half-open intervals. Frozen assignments fix both time and machine. A due time is soft, a deadline is hard. The default objective sums weighted late minutes. Makespan minimizes the latest resource release. To reserve a vehicle for a direct round trip, use a final operation covering both legs and set return_minutes to the time after delivery. The horizon includes the return. This models one order per trip.
- **Routing** uses a static directed matrix, in minutes, with the depot at index zero followed by stops in input order. Each vehicle may make one closed trip. Every stop is mandatory and unsplit. Windows limit service start inclusively. Waiting is permitted, service consumes time and the return deadline is mandatory. The objective counts driving including depot returns. The exact circuit formulation grows quadratically in stops per vehicle and targets small fleets.

## Planning 1.0 execution and evidence

The CLI prints JSON and exits with 0 for checked plans, 2 for invalid input, 3 for proven infeasibility and 4 for other unsuccessful runs. Python raises a validation or input exception for malformed specifications. Solve outcomes distinguish OPTIMAL, FEASIBLE, INFEASIBLE, UNKNOWN, VALIDATION_FAILED and SOLVER_ERROR. No unchecked plan is returned.

HiGHS defaults for allocation and inventory. Both also support CP-SAT. Scheduling and routing use CP-SAT. Search is single-worker with a configurable seed. The time limit applies to native search. Reported elapsed time also includes preparation and checking. Inputs are hashed after schema validation. Results preserve the solver version, settings, objective, bound and validation findings. For minimization the gap is (cost minus bound) divided by max(1, absolute cost). A null comparison means there is no checked, nonzero baseline. Only allocation and scheduling have baseline implementations.

Solver proof status applies to the submitted mathematical model. The independent checker verifies feasibility and objective arithmetic, not global optimality. HiGHS uses floating-point arithmetic. The adapters check integrality before converting decisions and the checkers recompute costs with integers. Keep sensible scales even inside the accepted ranges.

## Verification

```powershell
uv run --locked python -m pytest -q --cov=bdoptimizer --cov-report=term-missing
uv run --locked ruff check bdoptimizer tests benchmarks
uv run --locked ruff format --check bdoptimizer tests benchmarks
uv run --locked pyright
uv run --locked python benchmarks/run.py --seconds 5 --repeats 3
uv build --wheel
```

Tests include exhaustive small-instance comparisons, corrupted plans, bad input, conflicting budgets, zero demand, frozen schedules, inventory timing, asymmetric travel and solver timeouts. The benchmark emits one JSON record per run. Demand and resource generation use seed 17. Repetition changes the search seed. Fixed time limits can give different feasible incumbents across runs.

## Verification results for 0.2.0

Validated locally on 64-bit Windows, Python 3.13.13, OR-Tools 9.15.6755 and HiGHS 1.16.1. The automated suite covers four model families, tiny exhaustive oracles, conflicts, priority interruption, deliberately corrupted plans and all three published instances. See [benchmark sources](benchmarks/SOURCES.md) for provenance.

| Job shop | Initial lower bound | Dispatch baseline | Proven optimum |
| --- | ---: | ---: | ---: |
| FT06 | 47 | 71 | 55 |
| LA01 | 666 | 1078 | 666 |
| LA02 | 635 | 912 | 655 |

A local run of `benchmarks/run.py --seconds 5 --repeats 2` produced a checked optimum of 2,322,500 paise on the 2,000-lane synthetic allocation case in both runs. The synthetic 500-operation, 20-machine job shop had 31 weighted late minutes under dispatch and reached zero in both runs. A fixed time budget can give different results between machines. These measurements do not establish service levels or performance on customer data.

## Scope

The 1.1 registries are typed and allowlisted. They support strict minimization priorities, two-objective integer Pareto enumeration, explicit metric caps, pooled workforce and materials, and directed changeovers between operations. Changeover sequencing uses quadratic arcs per configured machine. The repair facility is restricted to explicitly priced metric limits. Planning 1.2 adds staffing and setup labor, recovery, multiple depots and additional optimization methods. Generated shift rosters, perishability, live traffic and general-purpose decomposition remain outside this release. No automatic operational release is included.
