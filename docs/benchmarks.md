# Benchmarks

The benchmark measures five engines: [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the native Rust engine used by sbmlsim, which compiles SBML model equations to native code through C, and roadrunner, COPASI, AMICI and OpenCOR, which run through the simulator of sbmlsim-compare on the same plans, see [The engines](engines.md). This page is what each of them costs and how closely each agrees with sbmlsim-core. `sbmlsim_compare.benchmark` loads, simulates and scans four packaged models of sbmlsim and one large model in every engine which is installed, compares the results with sbmlsim-core and writes the [measurement JSON](measurement.md) of the run (corpus `benchmark`), from which the tables and the figures of this page are written.

Read a cell together with its configuration. Every number belongs to one machine, one model, one number of output times, one number of points and one number of workers, and the engines change places when any of those change: the two sections after the tables measure the same scan again, cold against warm and over the width of the output grid, and the same two engines run between 6.8 times apart and 1.4 times apart across them. The tables answer "what does this cost here", they do not rank the engines.

## The run

The speed benchmarks run on a fixed machine, never on the shared runners of GitHub Actions, whose CPUs and neighbours change from one job to the next: the workflow `benchmark` (`.github/workflows/benchmark.yml`, started by hand, not on a schedule) runs `scripts/benchmark/run.sh` on the self-hosted runner of the machine `hu-gpu`, and publishes its measurements as a run of the kind `benchmark` of the [published results](published-results.md), which the [dashboard](dashboard/?run=benchmark&tab=timings&timing=overhead) shows. The run, step by step:

```bash
# 1. the newest versions: every engine and package at its newest release, sbmlsim at the head of develop
uv add --no-sync "sbmlsim @ git+https://github.com/matthiaskoenig/sbmlsim@develop"
uv lock --upgrade
uv sync --extra dev --extra amici
# 2. the native paths on the builds the Python paths run: the Rust crates at the tag of the
#    installed sbmlsim-core, libroadrunner at the commit of the installed wheel
native/rust/pin.sh "v$(uv run --no-sync python -c "from importlib.metadata import version; print(version('sbmlsim-core'))")"
cargo build --release --locked --manifest-path native/rust/Cargo.toml
native/cpp/build_roadrunner.sh -c "$(uv run --no-sync python -m sbmlsim_compare native roadrunner-commit)"
# 3. wait until the pinned CPUs and their siblings are idle and the load of the machine is low
uv run --no-sync python -m sbmlsim_compare.machine wait --cpus 120-127 --max-load 32 --out results/conditions.json
# 4. the engine benchmark and the native benchmark, pinned to one hardware thread of eight cores,
#    with the same wait before every model and before the native benchmark
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare.benchmark --workers 8 --measurements results/benchmark \
    --quiet 120-127 --max-load 32 --conditions results/conditions-models.json
uv run --no-sync python -m sbmlsim_compare.machine wait --cpus 120-127 --max-load 32 --out results/conditions-native.json
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native python results/tasks --out results/native
taskset -c 120-127 native/rust/target/release/sbmlsim-compare-native --out results/native results/tasks
taskset -c 120-127 native/cpp/build/sbmlsim-compare-cpp --out results/native results/tasks
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native amici results/tasks --out results/native
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native opencor results/tasks --out results/native
uv run --no-sync python -m sbmlsim_compare native check results/native --tasks results/tasks --engines core roadrunner amici opencor
# 5. the measurements into docs/data, and the tables and figures of this page from them
#    (`report --benchmark-page --figure` and `report --native-page --native-figure`)
uv run --no-sync python scripts/benchmark/page.py results
```

`scripts/benchmark/run.sh results` is steps 1 to 4 (the native tasks written before the wait, the harnesses of AMICI built before they are timed), with the settings of its header (`BENCHMARK_ENGINES`, `BENCHMARK_CPUS`, `BENCHMARK_MAX_LOAD`, `BENCHMARK_TIMEOUT`, `SBMLSIM_BRANCH`); a run whose machine does not become quiet within six hours, all its waits together, measures nothing more and fails with the exit code 75. With `BENCHMARK_ENGINES=develop` (`engines: develop` of the workflow, by hand) steps 1 and 2 build the heads of the development branches of the engines instead of taking their releases, see [The releases and the development heads](#the-releases-and-the-development-heads). Every measurement records the exact versions it ran with (`environment.packages` and `environment.sources`, the commit of a package installed from a repository, the tag and commit of the crates of the Rust path, the commit of libroadrunner of the C++ path), the CPUs it was pinned to and the load of the machine (`environment.machine.affinity` and `load`); `results/uv.lock` and `results/Cargo.lock` are the whole environment. Step 5 is the update of this page from a run (or from the artifact `measurements-benchmark` of a run of the workflow), the measurements committed to [`docs/data/benchmarks`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/benchmarks) and [`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native) by a pull request, so the page is always the tables and figures of committed data.

**Starting a run.** Nothing runs on a schedule: the suites are run locally from time to time. On `hu-gpu` run `scripts/benchmark/run.sh results` (steps 1 to 4 above). To start the workflow by hand: `gh-axi workflow run benchmark.yml --ref develop --field engines=release` (or `engines=develop` for the heads of the development branches).

**The machine.** `hu-gpu`: two AMD EPYC 7763 (64 cores and 128 hardware threads each, 256 in all, two NUMA nodes) with 2 TB of memory, Ubuntu 24.04, the frequency governor `schedutil`. It is shared with other work and has no CPU reserved for the benchmark, which needs root: the run pins itself to one hardware thread of each of eight cores of the second socket (`120-127`) and waits until those CPUs and their siblings (`248-255`) are idle (at most 5 % busy over 30 seconds) and the load average of the last minute is at most 32, an eighth of the hardware threads, and the conditions it measured with are written beside the measurements (`conditions.json` before, `after.json` after). The wait runs before every model of the engine benchmark (`--quiet`, `conditions-models.json`) and before the native benchmark (`conditions-native.json`, and `conditions-native-cpp.json` before its native paths, after the harnesses of AMICI are built from the replays of its Python path), not once before the whole run: the first run of the machine, run 47220456019 (measured 2026-12-03 22:48 to 2026-12-04 00:02 UTC), passed its single wait at a load of 0.76, and other work which started during its engine benchmark held the load at 66 to 99 from its third model to the end of its native benchmark, which the load each measurement records (`environment.machine.load`) shows, so no rule checked at the start alone can tell a quiet measurement. The busy share of the pinned CPUs and their siblings is the rule which guards the cores the run measures on, and it cannot be read while the run uses them; the load of the whole machine is the second rule because the run shares more than its cores with the other work, the memory bandwidth, the third level cache of a core complex and the power budget of the socket, which sets the clocks. A model is measured in turns of the engines, so a load which changes within a model reaches every engine of it alike, and the median of the rounds of a cell, below, keeps out a disturbance shorter than a round.

**The runner.** The runner of the machine is registered with the label `hu-gpu-benchmark`, which only the job `measure` of the workflow `benchmark` names, and runs as an unprivileged user from its crontab (`scripts/benchmark/runner/`). The repository is public, so a pull request of a fork could name the label in a workflow of its own; the hook of the runner (`job-started.sh`, `ACTIONS_RUNNER_HOOK_JOB_STARTED`), a file of the machine which no workflow can change, refuses every job but one of `benchmark.yml` of `develop` started by hand (`workflow_dispatch`, so nothing scheduled reaches the machine), before a step of it runs. The job reads the repository only (`contents: read`), and the publication runs on a hosted runner.

The large model is `benchmarks/models/machine_perfusion_liver_flat.xml`, the liver of a normothermic machine perfusion: 839 species, 1007 reactions, 570 parameters, 387 rules and 43 compartments in 2.6 MB, which is twelve times the largest packaged model, scanned over the flow of its pump. It is in the repository and no part of the package, so no install carries it, see `benchmarks/models/README.md`. One of its simulations is tens of seconds in COPASI, so it is scanned over as many points as the parallel scan has workers and uses fewer calls per round than the packaged models, which the first table of the run says of every model.

`--no-sync` keeps the environment as it is. COPASI and OpenCOR come with the extra `dev` and sbmlsim-core with every install, since its bindings are a dependency of sbmlsim in `uv.lock`. AMICI comes from the extra `amici` (`uv sync --extra dev --extra amici`), which is built from source, see [The extras](installation.md#the-extras); an environment without it measures the four other engines. An engine which is not installed is skipped and named below the table, so a shorter table is never a slow engine.

The dedicated five-model runner requests at least eight warm rounds for each Python and native timing, including perfusion. Cold measurements use one call. The other corpus workflows retain their own sampling settings.

What that leaves of a cell: a cell is the median of its rounds, each round the median of its timed calls, and the engines of a model take turns within a round. A median of medians is what makes a measurement on a machine which is not perfectly idle worth reading at all: a round which was slow because something else ran moves a mean and does not move a median, and an earlier version of this page reported means with their deviations, where a disturbed cell announced itself with a deviation of a quarter of its mean and had to be measured again. The ratios against sbmlsim-core are the other half of the same idea. A ratio of two medians measured in the same turns of the same run survives a machine which is uniformly busy, while the seconds do not, so the ratios are the part of this page which carries to another machine. Pinning is what makes either possible: an earlier unpinned measurement had roadrunner ahead of sbmlsim-core on the parallel scan of HCTZ, 0.506 seconds against 0.622, the opposite of every pinned run since.

## The figures

The first figure is the one aggregate of the page: the time of every engine relative to sbmlsim-core, `time(engine) / time(sbmlsim-core)` on the same model and measure, averaged over the five models with the geometric mean, which is the mean of ratios (an engine at half the time of sbmlsim-core on one model and at twice it on another is at 1, and the arithmetic mean, 1.25, would make each engine slower than the other). sbmlsim-core is exactly 1×, on the dashed line, and a dot right of it is that many times slower. A figure opens at its full size on a click.

[![The geometric mean over the five models of the time of every engine relative to sbmlsim-core, for one simulation, a serial scan and a parallel scan](images/benchmarks/engines-geomean.svg)](images/benchmarks/engines-geomean.svg)

Then a figure per model, a panel per measure and a row per engine, on a logarithmic axis of its own. The upper row of panels is the time of a cell, its ticks in µs, ms or s, the lower row the same cell relative to sbmlsim-core on the same model and measure, its ticks in multiples, with sbmlsim-core at 1× on the dashed line. The engines are named in the first panel of a row, which the panels right of it share. The dot of an engine is the median of its rounds, the same number the tables below carry, so a figure is the shape of a comparison and the tables are its digits. A dot and not a bar, because a bar on a logarithmic axis encodes its length as the logarithm of its value, and the engine of every row is named beside it, so a mark is never told apart by its colour alone. The name of a row carries the version the engine was measured at, e.g. `roadrunner 2.12.0.dev790`, so a figure says on its own which versions it compares, wherever it is read; the paragraph [What the tables say](#what-the-tables-say) below names them again with the commit of a package which was installed from a repository, and with the version of sbmlsim, the Python layer every engine of the figure is driven through. The colours are the palette of the site (`sbmlsim_compare.palette`, the light values of the [dashboard](dashboard/)), so one engine is one colour on every page, and sbmlsim-core draws its own benchmark with the same colours: each has a contrast of at least 3:1 against the white of the figure, and the five stay apart under deuteranopia, protanopia and tritanopia.

The models have a figure each and not a panel each of one figure, because their times are five orders of magnitude apart and are not comparable with each other: each is its own simulation over its own number of points, which the first table of the next section says of every model. The panels of a figure do not share their axis either, for the same reason within a model: a scan of 1000 points and one simulation are three orders apart. The ratios are comparable across models, which is why only they are averaged.

### repressilator

The repressilator, the oscillator of three genes.

[![repressilator: the median time of one simulation, a serial scan and a parallel scan in every engine, and each relative to sbmlsim-core](images/benchmarks/engines-repressilator.svg)](images/benchmarks/engines-repressilator.svg)

### demo

`demo`, the smallest packaged model.

[![demo: the median time of one simulation, a serial scan and a parallel scan in every engine, and each relative to sbmlsim-core](images/benchmarks/engines-demo.svg)](images/benchmarks/engines-demo.svg)

### midazolam

Midazolam, a physiologically based model of the drug.

[![midazolam: the median time of one simulation, a serial scan and a parallel scan in every engine, and each relative to sbmlsim-core](images/benchmarks/engines-midazolam.svg)](images/benchmarks/engines-midazolam.svg)

### hctz

HCTZ, the model of the tutorial and of the fitting example.

[![hctz: the median time of one simulation, a serial scan and a parallel scan in every engine, and each relative to sbmlsim-core](images/benchmarks/engines-hctz.svg)](images/benchmarks/engines-hctz.svg)

### perfusion

The liver of a machine perfusion, the large model.

[![perfusion: the median time of one simulation, a serial scan and a parallel scan in every engine, and each relative to sbmlsim-core](images/benchmarks/engines-perfusion.svg)](images/benchmarks/engines-perfusion.svg)

## The tables

<!-- the tables of the benchmark, written by `report --benchmark-page` -->

<div class="benchmark-tables" markdown>

### What every model was measured with

| model | output times | scan points | simulations | warm ups | rounds |
|---|---:|---:|---:|---:|---:|
| repressilator | 101 | 1000 | 20 | 3 | 8 |
| demo | 101 | 1000 | 20 | 3 | 8 |
| midazolam | 101 | 1000 | 20 | 3 | 8 |
| hctz | 101 | 1000 | 20 | 3 | 8 |
| perfusion | 101 | 8 | 3 | 1 | 8 |

### Loading a model

| model | engine | load s | first compile s | compile s | convert s | instantiate s |
|---|---|---:|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 0.00054 | 0.0155 | 0.0887 |  | 8.22e-06 |
| repressilator | roadrunner | 0.0199 | 0.0523 |  |  |  |
| repressilator | COPASI | 0.0557 | 0.0706 |  |  |  |
| repressilator | AMICI | 0.0257 | 0.0272 |  |  |  |
| repressilator | OpenCOR | 0.0301 | 0.0525 |  | 0.000591 | 0.0129 |
| demo | sbmlsim-core | 0.0015 | 0.00629 | 0.0939 |  | 8.12e-06 |
| demo | roadrunner | 0.0224 | 0.0596 |  |  |  |
| demo | COPASI | 0.0584 | 0.058 |  |  |  |
| demo | AMICI | 0.0282 | 0.0285 |  |  |  |
| demo | OpenCOR | 0.034 | 0.036 |  | 0.000512 | 0.0123 |
| midazolam | sbmlsim-core | 0.00201 | 0.0234 | 0.6 |  | 9.5e-05 |
| midazolam | roadrunner | 0.0218 | 0.245 |  |  |  |
| midazolam | COPASI | 0.182 | 0.168 |  |  |  |
| midazolam | AMICI | 0.0407 | 0.04 |  |  |  |
| midazolam | OpenCOR | 0.0999 | 0.096 |  | 0.00281 | 0.0898 |
| hctz | sbmlsim-core | 0.00233 | 0.0132 | 0.35 |  | 5.62e-05 |
| hctz | roadrunner | 0.0536 | 0.214 |  |  |  |
| hctz | COPASI | 0.184 | 0.178 |  |  |  |
| hctz | AMICI | 0.0578 | 0.0553 |  |  |  |
| hctz | OpenCOR | 0.0723 | 0.07 |  | 0.00304 | 0.0585 |
| perfusion | sbmlsim-core | 0.0275 | 0.324 | 28.6 |  | 0.00117 |
| perfusion | roadrunner | 1.5 | 4.32 |  |  |  |
| perfusion | COPASI | 8.26 | 5.79 |  |  |  |
| perfusion | AMICI | 1.29 | 1.21 |  |  |  |
| perfusion | OpenCOR | 2.81 | 2.42 |  | 0.0534 | 2.73 |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 0.696 | 0.757 | 0.141 |
| repressilator | roadrunner | 1.36 | 1.26 | 0.193 |
| repressilator | COPASI | 2.22 | 2.68 | 0.388 |
| repressilator | AMICI | 4.05 | 4.04 | 0.552 |
| repressilator | OpenCOR | 1.19 | 1.29 | 0.193 |
| demo | sbmlsim-core | 0.0894 | 0.0329 | 0.0343 |
| demo | roadrunner | 0.701 | 0.363 | 0.0764 |
| demo | COPASI | 1.78 | 1.96 | 0.314 |
| demo | AMICI | 3.49 | 2.9 | 0.453 |
| demo | OpenCOR | 0.697 | 0.588 | 0.11 |
| midazolam | sbmlsim-core | 0.863 | 1.1 | 0.386 |
| midazolam | roadrunner | 2.6 | 2.03 | 0.344 |
| midazolam | COPASI | 21.7 | 18.7 | 2.83 |
| midazolam | AMICI | 16.5 | 13.9 | 2.47 |
| midazolam | OpenCOR | 3.9 | 3.23 | 0.516 |
| hctz | sbmlsim-core | 1.16 | 1.29 | 0.414 |
| hctz | roadrunner | 2.73 | 2.35 | 0.377 |
| hctz | COPASI | 17.7 | 17.3 | 2.54 |
| hctz | AMICI | 14.8 | 14 | 2.29 |
| hctz | OpenCOR | 3.37 | 3 | 0.453 |
| perfusion | sbmlsim-core | 85.5 | 0.708 | 0.153 |
| perfusion | roadrunner | 131 | 0.984 | 0.226 |
| perfusion | COPASI | 6.68e+04 | 427 | 74.1 |
| perfusion | AMICI | 1.61e+03 | 9.01 | 2.95 |
| perfusion | OpenCOR | 2.52e+03 | 21.3 | 4.2 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 36.9 | 1.96 | 1.66 | 1.37 |
| repressilator | COPASI | 103 | 3.19 | 3.54 | 2.75 |
| repressilator | AMICI | 47.5 | 5.81 | 5.33 | 3.91 |
| repressilator | OpenCOR | 55.7 | 1.71 | 1.7 | 1.37 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 14.9 | 7.84 | 11 | 2.23 |
| demo | COPASI | 38.9 | 19.9 | 59.6 | 9.14 |
| demo | AMICI | 18.8 | 39 | 87.9 | 13.2 |
| demo | OpenCOR | 22.6 | 7.79 | 17.8 | 3.21 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 10.8 | 3.01 | 1.85 | 0.889 |
| midazolam | COPASI | 90.6 | 25.2 | 17.1 | 7.34 |
| midazolam | AMICI | 20.3 | 19.1 | 12.7 | 6.38 |
| midazolam | OpenCOR |  |  |  |  |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 23 | 2.35 | 1.82 | 0.911 |
| hctz | COPASI | 78.9 | 15.2 | 13.4 | 6.13 |
| hctz | AMICI | 24.8 | 12.7 | 10.8 | 5.53 |
| hctz | OpenCOR |  |  |  |  |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner |  |  |  |  |
| perfusion | COPASI |  |  |  |  |
| perfusion | AMICI |  |  |  |  |
| perfusion | OpenCOR |  |  |  |  |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 19.2 (4) | 3.23 (4) | 2.8 (4) | 1.25 (4) |
| **geometric mean of 5** | COPASI | 73.2 (4) | 12.5 (4) | 14.8 (4) | 5.8 (4) |
| **geometric mean of 5** | AMICI | 25.9 (4) | 15.3 (4) | 15.9 (4) | 6.54 (4) |
| **geometric mean of 5** | OpenCOR | 35.5 (2) | 3.65 (2) | 5.5 (2) | 2.1 (2) |

### The agreement with sbmlsim-core

| model | engine | max rel. diff. | max abs. diff. |
|---|---|---:|---:|
| repressilator | sbmlsim-core | 0 |  |
| repressilator | roadrunner | 4.28e-12 |  |
| repressilator | COPASI | 4.33e-09 |  |
| repressilator | AMICI | 3.70e-09 |  |
| repressilator | OpenCOR | 1.74e-10 |  |
| demo | sbmlsim-core | 0 | 0 |
| demo | roadrunner | 0 | 0 |
| demo | COPASI | 0 | 0 |
| demo | AMICI | 0 | 0 |
| demo | OpenCOR | 0 | 0 |
| midazolam | sbmlsim-core | 0 | 0 |
| midazolam | roadrunner | 1.70e-08 | 0 |
| midazolam | COPASI | 2.52e-07 | 1.64e-23 |
| midazolam | AMICI | 2.56e-07 | 0 |
| midazolam | OpenCOR | 7.90e-08 | 0 |
| hctz | sbmlsim-core | 0 | 0 |
| hctz | roadrunner | 1.20e-11 | 0 |
| hctz | COPASI | 1.63e-08 | 2.32e-21 |
| hctz | AMICI | 1.63e-08 | 0 |
| hctz | OpenCOR | 1.26e-08 | 0 |
| perfusion | sbmlsim-core | 0 | 0 |
| perfusion | roadrunner | 1.03e-05 | 0 |
| perfusion | COPASI | 7.81e-03 | 0 |
| perfusion | AMICI | 1.13e-05 | 0 |
| perfusion | OpenCOR | 9.75e-06 | 0 |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0 (git f823319b with changes), sbmlsim 0.71.1 (git c5e25f5e), sbmlsim-core 0.73.0, libroadrunner 2.12.0.dev790, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261205.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 8 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

- A cell is the median of the rounds of its model, each round the median of its timed calls: a round which was slow because the machine was doing something else moves a mean and not a median, which is why the tables report medians and no deviation.
- Comparisons require passing agreement with sbmlsim-core. OpenCOR also requires equivalent timed physical tolerance weights. The table relative to sbmlsim-core is the median of an engine divided by the median of sbmlsim-core on the same model and measure, so sbmlsim-core is exactly 1, a number above it is that many times its time and a number below it is a cell it loses. The rows `geometric mean` are the geometric mean of those ratios over the models, the mean of ratios, which does not depend on which side is the reference (a number in brackets is the models of a mean over fewer of them). The ratios are what carries from one machine to another; the seconds of the tables above belong to this one.
- `load s` is `load_model` with the model already compiled, `first compile s` the first load of that model in this process, the one which compiles it (the LLJIT of roadrunner, the module of sbmlsim-core); the runtime of sbmlsim-core is created once per process, so only the first model of a run pays it in this column. AMICI is loaded from a cache which was warmed before the measurement, so its compilation from cold, minutes per model, is not measured, and COPASI, which compiles the model on every load, and OpenCOR, which converts the model to CellML and compiles it on every load, have the same measurement twice.
- `compile s` and `instantiate s` are the compilation of the SBML into the module of sbmlsim-core and its instantiation in the runtime, which `load s` of the other engines does not break out. They are no part of `load s` of the core either, which finds the module compiled and instantiated (the engine keeps it per SBML and process), and they are part of its `first compile s`. For OpenCOR, `convert s` is the conversion of the SBML to CellML by sbml2cellml and `instantiate s` the load of the CellML in libOpenCOR with its instantiation, which compiles the code of the model; both are part of its `load s`.
- `simulate ms` is one `Simulator.simulate` at the defaults of `Simulator`, i.e. the tolerances a run has and not the tighter ones of the agreement below, which is measured in simulations of its own: every speed of this table is the speed of a run as a user gets it. `scan serial s` and `scan parallel s` are that simulation over the points of the scan on one worker and on the workers of the parallel scan below.
- The scan times are warm: every scan runs once before it is timed, so they exclude the pool of worker processes, which is kept per process and number of workers, the model every worker loads and compiles and the first batch of the threads of sbmlsim-core. A measurement which includes that first run is not the same measurement: it is several times larger for an engine whose parallel scan runs in worker processes, which carries the pool and one compilation of the model per worker, while sbmlsim-core, which starts no pool, pays only its own compilation there.
- The simulation of a model is its horizon with an equidistant output, which every engine computes alike (the steps of the integrator are each engine's own), in the time unit of the model: `repressilator` to 100 in 101 output times, its scan over `n` from 1.5 to 4.0; `demo` to 100 in 101 output times, its scan over `Km_A` from 0.5 to 2.0; `midazolam` to 1440 in 101 output times, its scan over `PODOSE_mid` from 5.0 to 100.0; `hctz` to 1440 in 101 output times, its scan over `PODOSE_hctz` from 5.0 to 100.0; `perfusion` to 60 in 101 output times, its scan over `Q_pump` from 0.0015 to 0.006. How much output a point has matters for the parallel scan of sbmlsim-core, see the workers of a parallel scan below.
- The workers of a parallel scan are 8 python processes for roadrunner, COPASI, AMICI and OpenCOR, which load the model in every worker, and for sbmlsim-core the threads of the engine inside one python process: `Simulator.run` hands the scan to the planner of sbmlsim-core, which integrates its points in batches on 8 threads of the engine (`scan_core.run_core`), so a run of the engine core starts no pool of processes at all and loads the model once. The two do not scale alike: a process runs the whole point, its integration and the python around it, while a thread of the engine integrates only and the one python process of the run assembles the result of every point itself, so the more output a point has, the less the threads gain.
- `max rel. diff.` and `max abs. diff.` are the agreement with sbmlsim-core at atol 1e-12 and rtol 1e-10: the largest difference of a column divided by the largest magnitude of that column in the core, and, for a column which is identically zero in the core, where a relative difference is undefined, the largest absolute difference. sbmlsim-core is the reference, COPASI is not bitwise reproducible across loads of a model. An empty `max abs. diff.` is a model without a column which is zero in the core.
- Another empty cell is a measurement which was not made. The dashboard sums these phases into its own, see [What the phases measure](#what-the-phases-measure).

</div>

<!-- the end of the tables -->

## What the tables say

<!-- the run of this page, written by `scripts/benchmark/page.py` -->

The tables and the figures of this page are run 47829530099 of the workflow `benchmark` measured on 2026-12-07 13:25 to 16:47 UTC, the run the [dashboard](dashboard/?run=benchmark) lists as measured at the same times, pinned to the CPUs 120-127 after its wait for a quiet machine: the load average of the last minute was 1.19 when the measurement started (`docs/data/conditions.json`) and 2.46 to 33.19 during its measurements (the load every measurement records, `environment.machine.load`). It measured sbmlsim 0.71.1 (git c5e25f5e), sbmlsim-core 0.73.0, libroadrunner 2.12.0.dev790, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261205.0 and sbml2cellml 0.6.2 (`docs/data/engines.json`).

<!-- the end of the run of this page -->

The [simulation and scan table](#one-simulation-and-a-scan) gives the measured durations for each Python engine. The [relative timing table](#relative-to-sbmlsim-core) includes a peer only when its output passed the numerical agreement check. OpenCOR comparisons also require equivalent physical tolerance weights. The count beside a geometric mean shows how many models qualified when fewer than five contributed. The [agreement table](#the-agreement-with-sbmlsim-core) retains the measured discrepancies, including those for perfusion.

## The native paths and the Python bindings

Every engine above runs through Python: sbmlsim-core through its bindings and sbmlsim, roadrunner, AMICI and OpenCOR through their bindings and sbmlsim-compare. The [native benchmark](native.md) measures the same simulation of every model on the native path of an engine as well, the raw speed of its Rust or C++ without Python: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI, the C++ library of libOpenCOR and a build of COPASI from the source of the wheel of python-copasi. A native path is proven to do the work of its Python path: it agrees with it bit for bit on the output of the simulation (the C++ path of AMICI on every call into AMICI, the C++ path of OpenCOR on the requested SBML rows and columns), on the same build of the engine. The C++ path of OpenCOR reads the CellML its Python path converted, so its load is the load of the CellML in libOpenCOR (`instantiate`) on both paths and the conversion by sbml2cellml is no part of the comparison; the tables below put its Python path against its C++ path as they do for the others. The C++ path of COPASI builds COPASI from the source distribution of the wheel the Python path runs, so both paths run one source, see [COPASI](native.md#copasi); it replays the simulation of a plan without events, changes or a steady state, which the five models of the benchmark have.

The overhead of the bindings is the time of the Python path over the time of the native path of the same engine on the same model and phase (`Python ÷ native`) and what the Python path adds (`Python − native`, in milliseconds), of one simulation and of the load, and the last table puts every path relative to sbmlsim-core native, the Rust path, which is exactly 1. The tables and the figures are written from the committed measurement JSON of the native benchmark ([`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native)) by `python -m sbmlsim_compare report <measurements> --native-page docs/benchmarks.md --native-figure docs/images/benchmarks/native.svg`.

The first figure is one simulation of every model on the native path of every engine (a hollow dot) and through its Python bindings (a filled dot of the same colour), on a logarithmic axis, so the distance of the two dots is the overhead of the bindings; the second is the geometric mean over the models of the overhead of the load and of one simulation, and of every path relative to sbmlsim-core native (Rust), which is 1×.

[![One simulation of every model in every engine with a native path: the time of the native path (hollow) and of the Python path (filled)](images/benchmarks/native.svg)](images/benchmarks/native.svg)

[![The geometric means over the models of the overhead of the Python bindings of the load and of one simulation, and of one simulation of every path relative to sbmlsim-core (Rust)](images/benchmarks/native-means.svg)](images/benchmarks/native-means.svg)

<!-- the native paths and the Python bindings, written by `report --native-page` -->

<div class="benchmark-tables" markdown>

What the tables say, for the run of the tables above (the same machine, CPUs and day):

- **One simulation.** The Python layer adds 0.107 ms to sbmlsim-core, 0.64 ms to roadrunner, 4.96 ms to AMICI and 0.591 ms to OpenCOR per simulation (the median over the models of `Python − native`). On the smallest model, `demo`, sbmlsim-core simulates in 0.00438 ms in Rust and 0.0362 ms through sbmlsim, 8.27 times; on the largest, `perfusion`, Python ÷ native is 1.02 for sbmlsim-core, 1.03 for roadrunner, 1.1 for AMICI and 0.987 for OpenCOR. The geometric mean of the overhead over the models is 1.68 for sbmlsim-core, 1.62 for roadrunner, 1.61 for AMICI and 2.91 for OpenCOR.
- **The raw speed.** Native against native, relative to the Rust of sbmlsim-core on the same model: roadrunner's C++ takes 1.65 to 34.4 times its time and OpenCOR's C++ takes 1.11 to 6.11 times its time. Even through its bindings sbmlsim-core is faster than roadrunner's C++ on `repressilator`, `demo`, `midazolam` and `hctz`.
- **Loading a model.** The load is each package's own model set-up and not one operation of the engines: Python ÷ native of the load is 13.4 to 77.4 for sbmlsim-core, 1.7 to 6.18 for roadrunner, 2,030 to 18,000 for AMICI and 0.997 to 1.13 for OpenCOR. sbmlsim-core through sbmlsim reads the SBML of the model and sets it up around the module the engine keeps compiled and instantiated, against the instantiation of the module on the Rust path. roadrunner reads the symbols and the units of the model in sbmlsim-compare beside the load from the cache of its JIT. AMICI imports the extension of the model and reads and transforms its SBML to find it in the cache, where the C++ path has the model linked in and only creates it. OpenCOR loads the same CellML into libOpenCOR on both paths.

### The overhead of the Python bindings

#### Simulate: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.537 | 0.654 | 1.22 | 0.117 |
| repressilator | roadrunner | C++ | 0.888 | 1.35 | 1.52 | 0.46 |
| repressilator | AMICI | C++ | 2.56 | 5.31 | 2.08 | 2.75 |
| repressilator | OpenCOR | C++ | 0.595 | 1.19 | 1.99 | 0.591 |
| demo | sbmlsim-core | Rust | 0.00438 | 0.0362 | 8.27 | 0.0319 |
| demo | roadrunner | C++ | 0.151 | 0.563 | 3.74 | 0.413 |
| demo | AMICI | C++ | 1.62 | 2.86 | 1.76 | 1.23 |
| demo | OpenCOR | C++ | 0.0267 | 0.556 | 20.8 | 0.53 |
| midazolam | sbmlsim-core | Rust | 0.562 | 0.669 | 1.19 | 0.107 |
| midazolam | roadrunner | C++ | 1.48 | 2.12 | 1.43 | 0.64 |
| midazolam | AMICI | C++ | 9.86 | 17.9 | 1.81 | 7.99 |
| midazolam | OpenCOR | C++ | 1.29 | 3.32 | 2.57 | 2.03 |
| hctz | sbmlsim-core | Rust | 0.937 | 1.03 | 1.1 | 0.0892 |
| hctz | roadrunner | C++ | 1.94 | 2.59 | 1.34 | 0.654 |
| hctz | AMICI | C++ | 10.5 | 15.4 | 1.47 | 4.96 |
| hctz | OpenCOR | C++ | 1.58 | 3.1 | 1.97 | 1.53 |
| perfusion | sbmlsim-core | Rust | 81.5 | 83.1 | 1.02 | 1.55 |
| perfusion | roadrunner | C++ | 121 | 125 | 1.03 | 3.98 |
| perfusion | AMICI | C++ | 853 | 936 | 1.1 | 83.6 |
| perfusion | OpenCOR | C++ | 2.48e+03 | 2.45e+03 | 0.987 | -31.1 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 1.68 | 0.107 |
| **over 5 models** | roadrunner | C++ |  |  | 1.62 | 0.64 |
| **over 5 models** | AMICI | C++ |  |  | 1.61 | 4.96 |
| **over 5 models** | OpenCOR | C++ |  |  | 2.91 | 0.591 |

#### Load: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.011 | 0.384 | 35 | 0.373 |
| repressilator | roadrunner | C++ | 4.31 | 26.6 | 6.18 | 22.3 |
| repressilator | AMICI | C++ | 0.00802 | 27.2 | 3.4e+03 | 27.2 |
| repressilator | OpenCOR | C++ | 12.3 | 13.9 | 1.13 | 1.55 |
| demo | sbmlsim-core | Rust | 0.0122 | 0.947 | 77.4 | 0.935 |
| demo | roadrunner | C++ | 3.69 | 19.1 | 5.19 | 15.5 |
| demo | AMICI | C++ | 0.00585 | 23.7 | 4.05e+03 | 23.7 |
| demo | OpenCOR | C++ | 11.9 | 12.3 | 1.03 | 0.407 |
| midazolam | sbmlsim-core | Rust | 0.0885 | 1.19 | 13.4 | 1.1 |
| midazolam | roadrunner | C++ | 10.6 | 18 | 1.7 | 7.41 |
| midazolam | AMICI | C++ | 0.0172 | 35 | 2.03e+03 | 35 |
| midazolam | OpenCOR | C++ | 72.6 | 80.3 | 1.11 | 7.66 |
| hctz | sbmlsim-core | Rust | 0.0611 | 1.52 | 24.9 | 1.46 |
| hctz | roadrunner | C++ | 19.3 | 48.6 | 2.51 | 29.2 |
| hctz | AMICI | C++ | 0.0175 | 53.3 | 3.05e+03 | 53.2 |
| hctz | OpenCOR | C++ | 52 | 53.4 | 1.03 | 1.43 |
| perfusion | sbmlsim-core | Rust | 1.18 | 22.5 | 19.1 | 21.3 |
| perfusion | roadrunner | C++ | 480 | 1.39e+03 | 2.89 | 909 |
| perfusion | AMICI | C++ | 0.0668 | 1.2e+03 | 1.8e+04 | 1.2e+03 |
| perfusion | OpenCOR | C++ | 2.22e+03 | 2.21e+03 | 0.997 | -7.53 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 28 | 1.1 |
| **over 5 models** | roadrunner | C++ |  |  | 3.31 | 22.3 |
| **over 5 models** | AMICI | C++ |  |  | 4.34e+03 | 35 |
| **over 5 models** | OpenCOR | C++ |  |  | 1.06 | 1.43 |

### Relative to sbmlsim-core native

Cross-engine ratios require a passing native comparison with sbmlsim-core. OpenCOR also requires equivalent timed physical tolerance weights.

| model | engine | path | simulate | load |
|---|---|---|---:|---:|
| repressilator | sbmlsim-core | Rust | 1 | 1 |
| repressilator | sbmlsim-core | Python | 1.22 | 35 |
| repressilator | roadrunner | C++ | 1.65 | 393 |
| repressilator | roadrunner | Python | 2.51 | 2.43e+03 |
| repressilator | OpenCOR | C++ | 1.11 | 1.12e+03 |
| repressilator | OpenCOR | Python | 2.21 | 1.26e+03 |
| demo | sbmlsim-core | Rust | 1 | 1 |
| demo | sbmlsim-core | Python | 8.27 | 77.4 |
| demo | roadrunner | C++ | 34.4 | 301 |
| demo | roadrunner | Python | 129 | 1.56e+03 |
| demo | OpenCOR | C++ | 6.11 | 969 |
| demo | OpenCOR | Python | 127 | 1e+03 |
| midazolam | sbmlsim-core | Rust | 1 | 1 |
| midazolam | sbmlsim-core | Python | 1.19 | 13.4 |
| midazolam | roadrunner | C++ | 2.64 | 120 |
| midazolam | roadrunner | Python | 3.78 | 204 |
| hctz | sbmlsim-core | Rust | 1 | 1 |
| hctz | sbmlsim-core | Python | 1.1 | 24.9 |
| hctz | roadrunner | C++ | 2.07 | 317 |
| hctz | roadrunner | Python | 2.77 | 795 |
| perfusion | sbmlsim-core | Rust | 1 | 1 |
| perfusion | sbmlsim-core | Python | 1.02 | 19.1 |
| **geometric mean of 5** | sbmlsim-core | Rust | 1 | 1 |
| **geometric mean of 5** | sbmlsim-core | Python | 1.68 | 28 |
| **geometric mean of 4** | roadrunner | C++ | 4.2 | 259 |
| **geometric mean of 4** | roadrunner | Python | 7.62 | 886 |
| **geometric mean of 2** | OpenCOR | C++ | 2.6 | 1.04e+03 |
| **geometric mean of 2** | OpenCOR | Python | 16.7 | 1.13e+03 |

- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI, the C++ library of libOpenCOR and a build of COPASI from the source of the wheel of python-copasi, see [Native benchmarks](native.md#copasi).
- `simulate` is the timed simulation of the model, at the settings of a run. `load` is a compiled model made ready to simulate: on the Python path `load_model` of the engine, which finds the model compiled, and on the native path the instantiation of the compiled module (sbmlsim-core), the load from the cache of the JIT (roadrunner) and the creation of the generated model (AMICI); for OpenCOR both paths are the load of the CellML in libOpenCOR with its instantiation (`instantiate`), which compiles the model, and the conversion of the SBML to CellML by sbml2cellml, which only the Python path runs, is no part of it.
- `Python ÷ native` is the overhead of the bindings, how many times the native time the Python path takes, and `Python − native` what they add per call in milliseconds. The rows `over n models` are the geometric mean of the ratios over the models, the mean of ratios, and the median of the differences.
- The last table puts every path of every engine relative to sbmlsim-core native (Rust) on the same model and phase, which is exactly 1; its rows `geometric mean` are the geometric mean over the models.
- A pair enters only when its native path agreed with its Python path bit for bit, the proof that both ran the same build on the same work (`agreement.python` of the native measurement, written by `native check`).

</div>

<!-- the end of the native paths -->

## What the phases measure

The [dashboard](dashboard/?run=benchmark&tab=timings&timing=overhead) compares the engines in five phases, which are sums of the phases the tables above measure, the same for every engine and path where the engine has them: `simulate`, a simulation of a loaded model; `load + simulate`, a model which is compiled already; `compile + load + simulate`, a model seen for the first time; `compile`; and `load`. The table is its "What the phases measure" for the measurements of this page, the engine benchmark and the native benchmark together (`sbmlsim_compare.timings`, `PHASE_TABLE`):

<!-- what the phases measure, written by `scripts/benchmark/page.py` -->

<div class="benchmark-tables" markdown>

| engine and path | Simulate | Load + simulate | Compile + load + simulate | Compile | Load |
|---|---|---|---|---|---|
| sbmlsim-core (Python) | simulate | load + simulate | compile + instantiate + load + simulate | compile | load |
| sbmlsim-core (Rust) | simulate | instantiate + simulate | compile + instantiate + simulate | compile | instantiate |
| roadrunner (Python) | simulate | load + simulate | first_compile + simulate | not separable | load |
| roadrunner (C++) | simulate | load + simulate | first_compile + simulate | not separable | load |
| COPASI (Python) | simulate | load + simulate | load + simulate | not separable | load |
| AMICI (Python) | simulate | load + simulate | not measured | not measured | load |
| AMICI (C++) | simulate | load + simulate | not measured | not measured | load |
| OpenCOR (Python) | simulate | load + simulate | load + simulate | not separable | load |
| OpenCOR (C++) | simulate | instantiate + simulate | instantiate + simulate | not separable | instantiate |

- Compile of roadrunner (Python, C++) is not separable: the LLJIT of roadrunner compiles the model inside its first load.
- Compile of COPASI (Python) is not separable: COPASI compiles the model on every load.
- Compile + load + simulate of AMICI (Python, C++) is not measured: the generation and the build of the C++ of the model are not measured.
- Compile of AMICI (Python, C++) is not measured: AMICI generates and builds the C++ of the model (minutes) before the measurement, into its cache.
- Compile of OpenCOR (Python, C++) is not separable: libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML.

</div>

<!-- the end of what the phases measure -->

## The releases and the development heads

The tables above are the newest releases of the engines, the headline of this page and of the default run. The workflow `benchmark` measures the heads of the development branches of the engines as well, started by hand with `engines: develop` (`gh-axi workflow run benchmark.yml --ref develop -f engines=develop`): sbmlsim-core at the head of its default branch, libroadrunner at the head of its branch `develop`, AMICI and libOpenCOR at the heads of their default branches, each built from source on the benchmark machine with its native path from the same commit, and COPASI and sbml2cellml at their releases. Such a run is published as a run of the benchmark with the `channel` `develop` (`run.json`), which the [dashboard](dashboard/?run=benchmark-develop&tab=timings&timing=overhead) shows next to the latest run of the releases, and its measurements are committed to `docs/data/develop` (`scripts/benchmark/page.py OUT --develop DEVELOP`), from which the tables below are written; every measurement records the commit of every engine it ran (`environment.sources`, and the version of the engine with its commit). The question they answer is what the next releases change: a ratio which moves between the two columns is a change of an engine, measured the same way on the same machine.

<!-- the releases and the development heads, written by `scripts/benchmark/page.py` -->

No run of the development heads is committed yet, so this section has no tables; the [dashboard](dashboard/?run=benchmark-develop&tab=timings&timing=overhead) shows the latest run of the development heads which was published.

<!-- the end of the development heads -->

## The sparse solver of roadrunner

The measurements of this section were made with sbmlsim 0.59 and its own engines, before the benchmark moved into this package.

The sparse linear solver of roadrunner is worth its own measurement, since it is the difference between a page where roadrunner is last on large models and one where it is first. `linear_solver` and `jacobian` are settings of `Simulator`, so the four combinations are measured in one process on the perfusion model, each the median of three rounds:

| `linear_solver` | `jacobian` | one simulation |
| --- | --- | ---: |
| `klu` | `sparse_difference_quotient` | 82.5 ms |
| `dense` | `difference_quotient` | 2410 ms |
| `dense` | `sparse_difference_quotient` | 2380 ms |
| `klu` | `difference_quotient` | 2430 ms |

The first row is what roadrunner 2.12 does by default and the second is what 2.11 did. Neither half helps alone: KLU with a dense difference quotient Jacobian falls back to the dense solver, and the sparse Jacobian with the dense solver saves nothing worth measuring, because the factorization and not the Jacobian evaluation is where a model of 919 states spends its time. A model with no sparsity pattern, for instance one under conserved moiety analysis, takes the dense path whatever these settings say. The packaged models are too small for any of this to matter: HCTZ has 22 states, where the dense factorization is a rounding error. The four rows were measured back to back in one process, each the median of three rounds of three simulations, which is what the ratio rests on.

## A cold scan and a warm scan are different measurements

The measurements of this section were made with sbmlsim 0.59 and its own engines, before the benchmark moved into this package; the command is the one which measures it now.

`scan serial s` and `scan parallel s` are warm: every scan of the table runs once before it is timed. That first run is where a parallel scan of roadrunner, COPASI or AMICI starts its pool of worker processes and every worker loads and compiles the model, and where sbmlsim-core compiles its module and starts its first batch of threads. `sbmlsim.parallel` keeps a pool per process and number of workers, so the second scan of a session finds all of it ready.

`--cold` times that first run as well and reports it next to the warm measurement. It is a cold measurement of the first model and engine of a process only, since the pool and the runtime of sbmlsim-core are kept per process, so each engine was measured in a run of its own, the HCTZ model over 1000 points on 8 workers:

```bash
# the cold scans of one engine next to its warm ones, in a process of its own
for engine in core roadrunner copasi amici; do
  taskset -c 0,2,4,6,8,10,12,14 uv run --no-sync python -m sbmlsim_compare.benchmark \
      --models hctz --engines "$engine" --workers 8 --cold
done
```

| engine | scan parallel cold s | scan parallel s | cold / warm |
| --- | ---: | ---: | ---: |
| sbmlsim-core | 0.180 | 0.160 | 1.1 |
| roadrunner | 1.22 | 0.246 | 5.0 |
| copasi | 2.74 | 1.63 | 1.7 |
| amici | 3.13 | 1.92 | 1.6 |

The first parallel scan of a process costs roadrunner 5.0 times its warm one, because it starts eight worker processes and loads the model in each of them, while sbmlsim-core, which starts no pool and whose native engine has nothing to compile at a first batch, pays a tenth of its scan for it. So the question being asked changes the margin by a factor of four, even where it does not change the order: the first scan of 1000 points in a process costs 0.180 s in sbmlsim-core against 1.22 s in roadrunner, 6.8 times, while in a session or a fit which scans again and again every later scan costs 0.160 s against 0.246 s, 1.5 times. A single number for "how much faster" says nothing unless it says which of the two it is, and at which output grid, see the next section. Until sbmlsim 0.30.0 the two engines changed places here, sbmlsim-core winning the cold scan and roadrunner the warm one; what removed that crossing was the native engine of the wheel and the instance, tolerances and targets which sbmlsim now keeps per model.

A serial scan has no cold run worth the name: the same four runs give 0.758 s cold against 0.755 s warm for sbmlsim-core, 1.52 against 1.50 for roadrunner, 11.5 against 11.4 for COPASI and 9.81 against 9.83 for AMICI, every one of them within the noise of its own measurement. The pool of worker processes is what a cold scan pays for.

## The sweep over the output times

Every table above measures one output grid, 101 output times, which says nothing about how an engine scales with the output. The sweep measures the timed simulation of every model of the benchmark at **8, 16, 32, 64, 128, 256, 512 and 1024 output times** and publishes each count as a dataset of its own (`sweep-8` to `sweep-1024` of the [dashboard](dashboard/?run=benchmark)), so a reader sees a line per engine and path over the output count and reads off where an engine stops being cheap.

It measures `simulate` and nothing else. A load and a compilation do not depend on the output at all, and a scan depends on its points as well as on the grid, so neither belongs in a figure of the output times; the [cold and warm scans](#a-cold-scan-and-a-warm-scan-are-different-measurements) and the [scan over the grid](#the-width-of-the-output-grid) below stay what they are. Every count is a dataset of its own because the published data keys an entry by its dataset, model, engine and path: one model measured at eight counts under one dataset would be one entry and seven silently dropped repeats. The counts are warm measurements, in rounds after warm ups as the benchmark is, so they are not pooled with the cold runs of the corpora.

```bash
# the sweep, a corpus per count, next to the benchmark above
uv run --no-sync python -m sbmlsim_compare.benchmark --sweep --measurements results/benchmark
```

<!-- the sweep over the output times, written by `report --sweep-page` -->

No run with a sweep over the output times is published yet, so this section has no figure.

<!-- the end of the sweep over the output times -->

## The width of the output grid

The measurements of this section were made with sbmlsim 0.59 and its own engines, before the benchmark moved into this package; the command is the one which measures it now. It is a record of what a wider grid cost a **scan** then, not a current measurement: [the sweep over the output times](#the-sweep-over-the-output-times) is the current one, of the timed simulation of every engine and path, and the numbers below have not been measured again since sbmlsim 0.59.

A thread of sbmlsim-core integrates while the one python process of the run assembles every result, so the wider the output grid of a point, the more of the run is that assembly. `--steps` scans every model on another equidistant grid, here the same scan of HCTZ, 1000 points on 8 workers, warm, with the two engines taking turns in one process:

```bash
# the same scan on four output grids, `steps + 1` output times per point
for steps in 10 25 100 400; do
  taskset -c 0,2,4,6,8,10,12,14 uv run --no-sync python -m sbmlsim_compare.benchmark \
      --models hctz --engines core roadrunner --workers 8 --steps "$steps"
done
```

| output times per point | sbmlsim-core s | roadrunner s | roadrunner / sbmlsim-core |
| ---: | ---: | ---: | ---: |
| 11 | 0.120 | 0.167 | 1.39 |
| 26 | 0.124 | 0.186 | 1.50 |
| 101 | 0.169 | 0.263 | 1.56 |
| 401 | 0.255 | 0.539 | 2.11 |

Both engines get slower with a wider grid, sbmlsim-core leads at every width, and the grid no longer eats its lead: 1.39 at eleven output times, 1.56 at 101 and 2.11 at 401, where roadrunner's parallel scan more than doubles between the last two widths and sbmlsim-core's grows by half. Until sbmlsim 0.30.0 this table read 1.68, 1.56, 1.23 and 0.99, a lead the grid ate until the two engines ran level at 401 output times. The serial scans of the same four runs are 0.672, 0.689, 0.745 and 0.959 seconds for sbmlsim-core against 1.12, 1.18, 1.51 and 2.70 for roadrunner, a lead of 1.7 to 2.8 which grows with the width without a dip.

What changed is sbmlsim and not the engine. The values of a point went from the solution into the result through four passes, two of which were waste: a selection of every column in order, which copied a whole solution to keep all of it, and a transpose of every chunk into the cube, which a chunk in the layout of the cube does not need. They are gone, and a run in the calling process now writes the values of a point straight into the result, so they are copied once instead of four times: the parallel scan of 401 output times went from 0.619 s to 0.247 s, and the assembly of the result, which was 112 ms of that scan, is 2 ms. roadrunner's serial scan gained a little from the same change, which was in its path too; its parallel scan did not, because its eight worker processes were already copying in parallel with each other. That is the part sbmlsim-core could not hide: it runs its threads in one process, so it paid the whole of the assembly in the open, and the measurement which looked like a limit of the engine was three unnecessary passes over 613 MB.

The tables at the top use 101 output times for every model. A single simulation assembles one solution, so none of this reaches it: there sbmlsim-core leads by 1.6 to 2.6 across the same four widths.

## Measuring your own model

The numbers which matter are the ones of your model on your machine. Everything of the benchmark is in `sbmlsim_compare.benchmark`, whose `measure` takes any model as a `ModelBenchmark` (its SBML, a simulation with an equidistant output and the entity its scan sets) through `catalogue=`:

```bash
# one model, a smaller scan, the tables, the figure and the measurement written out
mkdir -p results
uv run --no-sync python -m sbmlsim_compare.benchmark --models hctz --points 200 \
    --out results/tables.md --figure results/engines.svg --measurements results
```

`results/` is ignored by the repository, so the files do not turn up as changes of a checkout. The method is the one of a microbenchmark: the simulations of a cell are timed `--repetitions` times after three untimed ones (`WARMUPS` of the module), that is one round whose median is its time, and the cell is the median of `--rounds` such rounds; the engines of a model take turns within a round, so the machine treats them alike, and a model is measured on its own with the points and rounds it carries. A scan is seconds rather than milliseconds, so it runs once before the timed runs and then once per round. The agreement is measured in simulations of its own at atol 1e-12 and rtol 1e-10, where the engines agree, see [The engines](engines.md), while every speed of the table is measured at the defaults of `Simulator`, i.e. at the tolerances of a run. Pin the process to a fixed set of cores, as the runs of this page did, if you want numbers which compare across runs, and read the ratios rather than the seconds if you want to compare with the tables above: the medians survive a machine which is busy now and then, and the ratios survive a machine which is slower than this one throughout.
