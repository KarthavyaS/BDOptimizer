




# Job-shop data

The fixture in orlib.json contains numeric job routes transcribed from [OR-Library jobshop1](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/jobshop1.txt), contributed by Dirk C. Mattfeld and Rob J. M. Vaessens. Each job is an ordered array of [machine, duration] pairs. Machine numbers were shifted from zero-based to one-based. Durations are unchanged. The loader sets a horizon equal to the sum of processing times and minimizes makespan.

- **ft06** comes from H. Fisher and G. L. Thompson (1963), Industrial Scheduling, pp. 225-251.
- **la01 and la02** come from S. Lawrence (1984), Carnegie-Mellon University, resource-constrained project scheduling supplement.

Run `uv run python benchmarks/jobshop.py --seconds 10` for the static bound, checked baseline, solver bound and incumbent. Those three fixtures exercise classical job shops. Runtime depends on the machine and search budget.

## Capacitated warehouse location

The numerical data come from J. E. Beasley's OR-Library [CAP41](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/cap41.txt), [CAP61](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/cap61.txt) and [CAP74](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/cap74.txt). Compare to the [published costs](https://people.brunel.ac.uk/~mastjjb/jeb/orlib/files/capopt.txt). Each instance has 16 sites and 50 customers. All three share the same customer rows. cap41.json contains the base instance. variants.json supplies the other two sets of warehouse rows.

Each original customer cost is the cost of serving that customer's entire demand from one site. Multiply by 80 and divide by demand to obtain exact integer unit costs. Fixed opening costs are multiplied by 80. The transformed values are integral. Divide the returned objective by 80 to compare with the references.

| Instance | Published minimum | Integer target |
| --- | ---: | ---: |
| CAP41 | 1040444.375 | 83235550 |
| CAP61 | 932615.750 | 74609260 |
| CAP74 | 1034976.975 | 82798158 |

## Reproducing the qualification run

Run `uv run --locked python -m benchmarks.qualify --seconds 15 --repeats 2 --output benchmarks/results.json` from the engine directory. Each request gets its own time budget. The command exits with a failure if any case lacks a checked plan, if an exact method fails to prove a reference value, or if any method beats a reference or incorrectly claims optimality. It records gaps for approximate methods without requiring those methods to match the target. Relative excess equals (observed minus target) divided by target.

The two synthetic workloads use the fixed generator seed 17. The 500-operation case has 100 jobs, 20 machines and three alternatives per operation. The 100-operation subset requires one of six operators per operation, two minutes of rest, a 600-minute work limit, a common shift and material for 20 operations initially with another 80 units at minute 110. Both minimize weighted late minutes. They have no external reference. Nonnegativity proves that zero is optimal. These are regression workloads, not production traces.

The JSON report includes versions, input hashes, seeds, elapsed seconds, objectives, bounds, reference values, initial scores where available and Benders cut counts. Scheduling scores contain [primary objective, changes]. A budget is a search limit, not a service-level guarantee. Time-limited incumbents may vary with CPU load.

## Planning 1.3 scale and regression suite

The industrial module generates synthetic flexible job shops. It uses 40 machines, one outage per machine, five operations per job, processing times from 6 to 26 minutes, staggered releases, due dates and integer weights. Seeds 17 and 43 produce different inputs at each size. The numbers of eligible machines per operation are 2, 4 and 3 for 10,000, 12,500 and 20,000 operations respectively.

Each pass solves six workloads sequentially, then the two 10,000-operation cases concurrently in two separate processes. Wall time covers the engine call including validation, solution construction and checking. It excludes input generation, interpreter startup, pool startup and writing results. Each solve has a six-second search budget. Machine load can change results. The input hash, algorithm scores, global bound, elapsed time and window counters are recorded for each workload.

```powershell
uv run --locked python -m benchmarks.industrial --reference benchmarks/industrial-baseline.json --output dist/performance.json
```

Create the dist directory first if running this command in a fresh tree. Alternatively, use `uv run --locked python -m scripts.qualify_v04` to prepare it and run every check. The performance comparison checks input hashes, seed, time budget, checked plans, incumbent retention and the 96-operation repair limit. Initial local thresholds flag more than 3% greater cost or more than 75% longer wall time than the saved baseline on the same case. Those are configurable engineering tolerances in regressions(), not customer service commitments. Use a new output path and omit --reference to establish a separate baseline on another machine.

The weighted tardiness lower bound includes a capacity argument. At each integer minute, consider jobs past their effective due time, including return time. Subtract the maximum possible processing by that minute from their total minimum work. Any positive deficit must belong to unfinished jobs. Divide by the largest minimum work per unit weight among those jobs to obtain a lower bound on outstanding weight. Sum the bound over time with exact rational arithmetic. Take the larger of this bound and the existing schedule bounds. This argument relaxes machine eligibility, outages and release dates, so the gap may remain wide.

The saved industrial-baseline.json and industrial-repeat.json reports are the first two public-API runs during 0.4.0 development. A separate combined qualification run, industrial-slow-run.json, exceeded the original time limits in six comparisons. All its plans passed feasibility and objective checks. The intermediate run in industrial-intermediate.json recorded three runtime regressions after calendar compression and infeasible alternative pruning. The same baseline is used for the final comparison in industrial-final.json.

The final algorithm uses the smaller of the caller's movable-operation cap and an estimate based on 180 movable operations per second of remaining budget divided by the number of windows, with a minimum estimate of eight. Weighted tardiness repairs prioritize jobs with greater late costs and later operations in the chain. The estimate is a tunable heuristic. Because time influences the search, repeat results can differ. A small change in runtime can change how many operations the model reopens. A missed threshold should prompt investigation on the same machine.

The earlier results.json is retained as an archive of the 0.3.0 suite.

## 0.5.0 qualification

Run `python -m scripts.qualify_v05` in the locked project environment. The original quality-results.json and concurrency-results.json reports are retained. The release archive also includes repeat runs in dist/quality-v05.json and dist/concurrency-v05.json. Wall time measures local conditions, including CPU load. Use repeated measurements on the same host for capacity planning.

- Scheduling uses all six inputs in industrial-final.json. The generator must match each archived hash before wrapping the problem in Planning 1.4. The seed, soft time budget and repair limits are carried over. A worse objective or a weaker lower bound fails the comparison. Time-dependent search can yield different plans on repeat runs.
- The published set combines the three job shops and three capacitated warehouse problems described above with [Augerat A-n32-k5](https://github.com/mkalinowski/CVRP/blob/master/dane/A-n32-k5.vrp). augerat.json contains the numeric coordinates and demands, depot first. Use 5 vehicles of capacity 100, round each edge to the nearest integer and compare to 784. The external reference is used only for scoring. The solver must justify its own status. The large synthetic cases use uniform integer coordinates from -1,000 through 1,000, demands 1 through 8, capacity 100 and fleet size equal to total demand divided by 93 rounded up.
- passenger_series.json contains monthly [AirPassengers](https://stat.ethz.ch/R-manual/R-devel/library/datasets/html/AirPassengers.html) counts in thousands from 1949 through 1960, transcribed from [CSV](https://raw.githubusercontent.com/jbrownlee/Datasets/master/airline-passengers.csv). The 12 months in 1960 are held out. For each month, add each of the ten same-month annual changes from 1950-1959 to its 1959 count to form ten equally weighted scenarios. Each month is solved independently, with two locations and two periods. The seasonal baseline commits the 1959 count. For actual demand d and committed quantity q, realized cost is 3q + max(q - d, 0) + 7 max(d - q, 0). The baseline totaled 19,438, the expected-cost policy 18,090 and the worst-case policy 17,898. These are simulated costs on a historical proxy. One held-out year cannot establish that a criterion will outperform another on customer operations.
- The concurrency check submits four 1,000-stop requests to two workers with two waiting slots and a sampled budget of 768 MiB per worker. It verifies the returned plans and checks overload rejection and deadline handling. This is a local functional stress test. It does not measure sustained throughput, tenant isolation or production tail latencies.

## 0.6.0 qualification

Run `uv run --locked python -m scripts.qualify_v06` from the engine package. The release run is in convergence-results.json and sustained-release.json. The initial worker batch is kept in sustained-results.json to show host timing variation. The release archive includes the development comparison in dist/convergence-first.json. The final version tries the primary price vector again with chain offsets when the secondary bound fails to improve it and the time budget permits.

1. Scheduling regenerates all six inputs from industrial-final.json. Both the original and the 1.4 wrapper hashes must match the archived inputs before solving a new 1.5 portfolio. Each solver has a six-second soft search limit. Wall measurements include input validation, optimization and the built-in plan check. Verification runs separately. The benchmark fails on any increase in cost, decrease in lower bound or failure to reduce relative gap. Seeded runs can differ when timing changes the search path. Development wall time exceeded six seconds on both largest cases.
2. The Augerat case uses the same 31 stops as 0.5.0, an eight-second search budget and at most 35 pricing rounds. The regression check requires the 784 reference objective and a stronger bound than 445. The large static delivery generator uses 3,000 stops and seed 17 with the existing 1.4 sweep method. The large run checks feasibility and bound consistency. It has no known optimal cost.
3. Selection trains on the cross product of 250 and 600 operations, one, two and four choices, and seeds 7 and 23. The three 500-operation holdouts use seed 31. The comparison limits both methods to one priority trial without window repair. Other portfolio steps can still select the winning plan.
4. Each local stress run cycles through 1,000-stop delivery, a 350-operation single-worker portfolio and the five-stop column example. Two workers handle 24 submissions with at most two waiting. Completion triggers another submission until all jobs have entered. Durations include queueing, process startup, solving and response checking. The 768 MiB resident limit is sampled per child. All 24 passed in both runs. Local p95 was 9.81 and 6.96 seconds respectively. These short measurements cannot establish sustained production service levels.

### Optional local cases

Place one anonymized Planning 1.4 or 1.5 request per JSON file in a dedicated directory. Run `uv run --locked python -m benchmarks.convergence --cases .\cases --seconds 30 --output dist\local-report.json` with a fresh output name. The command checks plans and writes hashes, costs, bounds, gaps, feasibility, optimality and timing. It stops on invalid requests or missing feasible plans. Keep the reports private when costs or hashes could be sensitive. This path was exercised with bundled examples only.

## 0.7.0 qualification

See [ASU methodology and comparisons](ASU.md) for the seven cases selected from Hans Mittelmann's 4 August 2026 routing table. The release includes the [normalized X inputs](asu-x.json) and [raw plans](asu-results.json). Per-instance numerical data came from CVRPLIB instance downloads 158–164. The route convention can be checked at the [first case](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/plot/158) and the [last case](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/plot/164). Best-known costs are the ASU snapshot.

The [scheduling comparison](decomposition-results.json) is separate and uses the six BDOptimizer workloads from 0.6.0. Hashes are recomputed against the original 1.5 request. The 1.6 request solves the same jobs under a six-second soft search limit. Time includes solving and the built-in plan check. Replay follows separately. The gate fails for increased cost, a weaker lower bound or a larger gap.

| Operations | Seed | 0.6 cost | 0.7 cost | Old bound | New bound | Old gap | New gap |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10,000 | 17 | 1,944,215 | 1,937,995 | 739,651 | 743,643 | 61.96% | 61.63% |
| 10,000 | 43 | 1,992,771 | 1,989,025 | 749,538 | 752,331 | 62.39% | 62.18% |
| 12,500 | 17 | 1,194,652 | 1,188,750 | 157,107 | 181,072 | 86.85% | 84.77% |
| 12,500 | 43 | 1,261,032 | 1,231,086 | 162,393 | 163,241 | 87.12% | 86.74% |
| 20,000 | 17 | 4,844,565 | 4,835,971 | 1,726,918 | 1,730,682 | 64.35% | 64.21% |
| 20,000 | 43 | 5,167,773 | 5,123,080 | 1,855,776 | 1,860,576 | 64.09% | 63.68% |

All plans are feasible with open proof gaps. Priors were explored on the generator during development. This measures regression on known cases. It cannot establish generalization to unseen customer workloads.
