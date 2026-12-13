# BDOptimizer 0.7.0 • ASU capacitated vehicle routing results

BDOptimizer returned seven feasible route plans. Its shifted geometric mean distance above the reference was **2.219%**. None matched the reference. The largest relative shortfall was 3.81% on X-n129-k18. The closest was 0.60% on X-n115-k10.

## Scope and provenance

The [ASU optimization index](https://plato.asu.edu/bench.html) links to Hans Mittelmann's [4 August 2026 CVRP benchmark](https://plato.asu.edu/ftp/hex_hgs.html). This release covers every case in the 300-second group, the first seven rows of Set X. The remaining X, XL and AGS instances and other problem families on that index are outside this run.

The [dataset](asu-x.json) stores the numerical coordinates, demands and capacities from CVRPLIB. The first row is the depot. Each stop ID is the original node number minus one. The source file for each row is linked below. CVRPLIB specifies a [free number of routes and nearest-integer Euclidean edge costs](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/plot/158). The k suffix is not a fleet cap. The solver receives an upper limit of one vehicle per customer. Search can use fewer. The best-known solution cost (BKS) is used only for scoring.

| Instance | BKS | BDOptimizer | Excess over BKS | Trips | Seconds | HGS | Hexaly | PyVRP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [X-n101-k25](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/158) | 27591 | 28380 | 2.86% | 26 | 299.96 | 27591 | 27591 | 27591 |
| [X-n106-k14](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/159) | 26362 | 26958 | 2.26% | 14 | 299.96 | 26376 | 26362 | 26378 |
| [X-n110-k13](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/160) | 14971 | 15389 | 2.79% | 13 | 299.96 | 14971 | 14971 | 14971 |
| [X-n115-k10](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/161) | 12747 | 12823 | 0.60% | 10 | 299.86 | 12747 | 12747 | 12747 |
| [X-n120-k6](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/162) | 13332 | 13588 | 1.92% | 6 | 300.85 | 13332 | 13332 | 13332 |
| [X-n125-k30](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/163) | 55539 | 56405 | 1.56% | 31 | 300.01 | 55539 | 55700 | 55539 |
| [X-n129-k18](https://galgos.inf.puc-rio.br/cvrplib/index.php/en/download/instance/164) | 28940 | 30042 | 3.81% | 18 | 299.97 | 28940 | 28940 | 28995 |

The last three columns are reference results from ASU. Only BDOptimizer was executed locally. Using the same seven rows and unrounded percentage gaps, the shifted geometric means are 0.008% for HGS, 0.041% for Hexaly and 0.036% for PyVRP. These are subset calculations. ASU's published scaled means cover a different population.

## Measurement

- All seven independent processes ran concurrently on Windows with Python 3.13.13 and OR-Tools 9.15.6755, one solve each, seed 1 and a 300-second soft limit per request. Search used one CP-SAT worker per process. One request finished 0.85 seconds over budget. Hardware, contention and solver implementations differ from ASU. These results measure local quality and cannot establish comparative solver speed.
- The [raw report](asu-results.json) stores every route, input fingerprint, improvement trace, elapsed time and bound. Each route was replayed from the raw points with integer square roots. Every customer must occur once, each trip must fit capacity and depot departure and return must be charged. The regression suite also rejects missing customers and overloaded trips.
- Percentage excess is 100 × (cost − BKS) / BKS. Given seven such percentages g, the [shifted geometric mean](https://plato.asu.edu/ftp/shgeom.html) used here is exp(mean(log(10 + g))) − 10. No scaling against the fastest or best solver is applied.
- The engine's proof gap measures (cost − lower bound) / cost. It ranged from 39.09% to 74.61%. A small difference from BKS does not establish a tight mathematical bound. All seven plans remain FEASIBLE.
- All seven cases used guided search with route recombination. Exact branch-and-price is limited to 11 stops and was tested separately against a subset solver.

## Reproduction

Run the following from the engine directory. Choose a fresh output name for each run. Use fewer workers to reduce CPU and memory pressure.

```powershell
uv sync --locked
uv run --locked python -m pytest tests/test_decomposition.py -k asu
uv run --locked python -m benchmarks.asu --workers 7 --seconds 300 --output dist/asu-new.json
```

No downloads are required after installing the locked dependencies. The harness checks a SHA-256 digest of the normalized inputs and targets. Time-limited search results can vary.
