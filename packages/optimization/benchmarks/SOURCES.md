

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
