# Benchmarks

The benchmark measures five engines: [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the Rust engine of sbmlsim compiled to WebAssembly, which runs through the simulator of sbmlsim, and roadrunner, COPASI, AMICI and OpenCOR, which run through the simulator of sbmlsim-compare on the same plans, see [The engines](engines.md). This page is what each of them costs and how closely each agrees with sbmlsim-core. `sbmlsim_compare.benchmark` loads, simulates and scans four packaged models of sbmlsim and one large model in every engine which is installed, compares the results with sbmlsim-core and writes the [measurement JSON](measurement.md) of the run (corpus `benchmark`), from which the tables and the figures of this page are written.

Read a cell together with its configuration. Every number belongs to one machine, one model, one number of output times, one number of points and one number of workers, and the engines change places when any of those change: the two sections after the tables measure the same scan again, cold against warm and over the width of the output grid, and the same two engines run between 6.8 times apart and 1.4 times apart across them. The tables answer "what does this cost here", they do not rank the engines.

## The run

The speed benchmarks run on a fixed machine, never on the shared runners of GitHub Actions, whose CPUs and neighbours change from one job to the next: the workflow `benchmark` (`.github/workflows/benchmark.yml`, weekly and on demand) runs `scripts/benchmark/run.sh` on the self-hosted runner of the machine `hu-gpu`, and publishes its measurements as a run of the kind `benchmark` of the [published results](published-results.md), which the [dashboard](dashboard/?run=benchmark&tab=timings&timing=overhead) shows. The run, step by step:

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
uv run --no-sync python -m sbmlsim_compare native check results/native --tasks results/tasks --engines core roadrunner amici
# 5. the measurements into docs/data, and the tables and figures of this page from them
#    (`report --benchmark-page --figure` and `report --native-page --native-figure`)
uv run --no-sync python scripts/benchmark/page.py results
```

`scripts/benchmark/run.sh results` is steps 1 to 4 (the native tasks written before the wait, the harnesses of AMICI built before they are timed), with the settings of its header (`BENCHMARK_ENGINES`, `BENCHMARK_CPUS`, `BENCHMARK_MAX_LOAD`, `BENCHMARK_TIMEOUT`, `SBMLSIM_BRANCH`); a run whose machine does not become quiet within six hours, all its waits together, measures nothing more and fails with the exit code 75. With `BENCHMARK_ENGINES=develop` (`engines: develop` of the workflow, by hand) steps 1 and 2 build the heads of the development branches of the engines instead of taking their releases, see [The releases and the development heads](#the-releases-and-the-development-heads). Every measurement records the exact versions it ran with (`environment.packages` and `environment.sources`, the commit of a package installed from a repository, the tag and commit of the crates of the Rust path, the commit of libroadrunner of the C++ path), the CPUs it was pinned to and the load of the machine (`environment.machine.affinity` and `load`); `results/uv.lock` and `results/Cargo.lock` are the whole environment. Step 5 is the update of this page from a run (or from the artifact `measurements-benchmark` of a run of the workflow), the measurements committed to [`docs/data/benchmarks`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/benchmarks) and [`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native) by a pull request, so the page is always the tables and figures of committed data.

**The machine.** `hu-gpu`: two AMD EPYC 7763 (64 cores and 128 hardware threads each, 256 in all, two NUMA nodes) with 2 TB of memory, Ubuntu 24.04, the frequency governor `schedutil`. It is shared with other work and has no CPU reserved for the benchmark, which needs root: the run pins itself to one hardware thread of each of eight cores of the second socket (`120-127`) and waits until those CPUs and their siblings (`248-255`) are idle (at most 5 % busy over 30 seconds) and the load average of the last minute is at most 32, an eighth of the hardware threads, and the conditions it measured with are written beside the measurements (`conditions.json` before, `after.json` after). The wait runs before every model of the engine benchmark (`--quiet`, `conditions-models.json`) and before the native benchmark (`conditions-native.json`, and `conditions-native-cpp.json` before its native paths, after the harnesses of AMICI are built from the replays of its Python path), not once before the whole run: the run of 2026-12-04 passed its single wait at a load of 0.76, and other work which started during its engine benchmark held the load at 66 to 99 from its third model to the end of its native benchmark, which the load each measurement records (`environment.machine.load`) shows, so no rule checked at the start alone can tell a quiet measurement. The busy share of the pinned CPUs and their siblings is the rule which guards the cores the run measures on, and it cannot be read while the run uses them; the load of the whole machine is the second rule because the run shares more than its cores with the other work, the memory bandwidth, the third level cache of a core complex and the power budget of the socket, which sets the clocks. A model is measured in turns of the engines, so a load which changes within a model reaches every engine of it alike, and the median of the rounds of a cell, below, keeps out a disturbance shorter than a round.

**The runner.** The runner of the machine is registered with the label `hu-gpu-benchmark`, which only the job `measure` of the workflow `benchmark` names, and runs as an unprivileged user from its crontab (`scripts/benchmark/runner/`). The repository is public, so a pull request of a fork could name the label in a workflow of its own; the hook of the runner (`job-started.sh`, `ACTIONS_RUNNER_HOOK_JOB_STARTED`), a file of the machine which no workflow can change, refuses every job but one of `benchmark.yml` of `develop` started by its schedule or by hand, before a step of it runs. The job reads the repository only (`contents: read`), and the publication runs on a hosted runner.

The large model is `benchmarks/models/machine_perfusion_liver_flat.xml`, the liver of a normothermic machine perfusion: 839 species, 1007 reactions, 570 parameters, 387 rules and 43 compartments in 2.6 MB, which is twelve times the largest packaged model, scanned over the flow of its pump. It is in the repository and no part of the package, so no install carries it, see `benchmarks/models/README.md`. One of its simulations is tens of seconds in COPASI, so it is scanned over as many points as the parallel scan has workers and measured in fewer and shorter rounds than the packaged models, which the first table of the run says of every model.

`--no-sync` keeps the environment as it is. COPASI comes with the extra `dev` and sbmlsim-core with every install, since its bindings are a dependency of sbmlsim in `uv.lock`. AMICI comes from the extra `amici` (`uv sync --extra dev --extra amici`), which is built from source, see [Optional packages](https://matthiaskoenig.github.io/sbmlsim/installation/#optional-packages); a plain `uv run`, which syncs the environment to the lock, uninstalls it and measures the three other engines. An engine which is not installed is skipped and named below the table, so a shorter table is never a slow engine.

What that leaves of a cell: a cell is the median of its rounds, each round the median of its timed calls, and the engines of a model take turns within a round. A median of medians is what makes a measurement on a machine which is not perfectly idle worth reading at all: a round which was slow because something else ran moves a mean and does not move a median, and an earlier version of this page reported means with their deviations, where a disturbed cell announced itself with a deviation of a quarter of its mean and had to be measured again. The ratios against sbmlsim-core are the other half of the same idea. A ratio of two medians measured in the same turns of the same run survives a machine which is uniformly busy, while the seconds do not, so the ratios are the part of this page which carries to another machine. Pinning is what makes either possible: an earlier unpinned measurement had roadrunner ahead of sbmlsim-core on the parallel scan of HCTZ, 0.506 seconds against 0.622, the opposite of every pinned run since.

## The figures

The first figure is the one aggregate of the page: the time of every engine relative to sbmlsim-core, `time(engine) / time(sbmlsim-core)` on the same model and measure, averaged over the five models with the geometric mean, which is the mean of ratios (an engine at half the time of sbmlsim-core on one model and at twice it on another is at 1, and the arithmetic mean, 1.25, would make each engine slower than the other). sbmlsim-core is exactly 1, on the dashed line, and a dot right of it is that many times slower.

![The geometric mean over the five models of the time of every engine relative to sbmlsim-core](images/benchmarks/engines-geomean.svg)

Then a figure per model, a panel per measure and a row per engine, on a logarithmic axis of its own. The upper row of panels is the time of a cell in seconds or milliseconds, the lower row the same cell relative to sbmlsim-core on the same model and measure, with sbmlsim-core at 1 on the dashed line. The dot of an engine is the median of its rounds, the same number the tables below carry, so a figure is the shape of a comparison and the tables are its digits. A dot and not a bar, because a bar on a logarithmic axis encodes its length as the logarithm of its value, and the engine of every row is named beside it, so a mark is never told apart by its colour alone. The colours are the palette of the site (`sbmlsim_compare.palette`, the light values of the [dashboard](dashboard/)), so one engine is one colour on every page, and sbmlsim-core draws its own benchmark with the same colours: each has a contrast of at least 3:1 against the white of the figure, and the four stay apart under deuteranopia, protanopia and tritanopia.

The models have a figure each and not a panel each of one figure, because their times are five orders of magnitude apart and are not comparable with each other: each is its own simulation over its own number of points, which the first table of the next section says of every model. The panels of a figure do not share their axis either, for the same reason within a model: a scan of 1000 points and one simulation are three orders apart. The ratios are comparable across models, which is why only they are averaged.

### repressilator

The repressilator, the oscillator of three genes.

![The engines of repressilator: one simulation and the scans](images/benchmarks/engines-repressilator.svg)

### demo

`demo`, the smallest packaged model.

![The engines of demo: one simulation and the scans](images/benchmarks/engines-demo.svg)

### midazolam

Midazolam, a physiologically based model of the drug.

![The engines of midazolam: one simulation and the scans](images/benchmarks/engines-midazolam.svg)

### hctz

HCTZ, the model of the tutorial and of the fitting example.

![The engines of hctz: one simulation and the scans](images/benchmarks/engines-hctz.svg)

### perfusion

The liver of a machine perfusion, the large model.

![The engines of perfusion: one simulation and the scans](images/benchmarks/engines-perfusion.svg)

## The tables

<!-- the tables of the benchmark, written by `report --benchmark-page` -->

### What every model was measured with

| model | output times | scan points | simulations | warm ups | rounds |
|---|---:|---:|---:|---:|---:|
| repressilator | 101 | 1000 | 20 | 3 | 5 |
| demo | 101 | 1000 | 20 | 3 | 5 |
| midazolam | 101 | 1000 | 20 | 3 | 5 |
| hctz | 101 | 1000 | 20 | 3 | 5 |
| perfusion | 101 | 8 | 3 | 1 | 3 |

### Loading a model

| model | engine | load s | first compile s | compile s | instantiate s |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 0.00066 | 0.0209 | 0.00095 | 0.00028 |
| repressilator | roadrunner | 0.0195 | 0.0542 |  |  |
| repressilator | copasi | 0.0543 | 0.0703 |  |  |
| repressilator | amici | 0.0252 | 0.0254 |  |  |
| demo | sbmlsim-core | 0.00129 | 0.0108 | 0.00171 | 0.000291 |
| demo | roadrunner | 0.0189 | 0.0575 |  |  |
| demo | copasi | 0.0495 | 0.052 |  |  |
| demo | amici | 0.0239 | 0.0236 |  |  |
| midazolam | sbmlsim-core | 0.00179 | 0.0171 | 0.00852 | 0.000923 |
| midazolam | roadrunner | 0.0185 | 0.214 |  |  |
| midazolam | copasi | 0.16 | 0.15 |  |  |
| midazolam | amici | 0.0356 | 0.0338 |  |  |
| hctz | sbmlsim-core | 0.00228 | 0.012 | 0.00787 | 0.000782 |
| hctz | roadrunner | 0.0517 | 0.214 |  |  |
| hctz | copasi | 0.181 | 0.175 |  |  |
| hctz | amici | 0.0563 | 0.0535 |  |  |
| perfusion | sbmlsim-core | 0.0266 | 0.266 | 0.397 | 0.0122 |
| perfusion | roadrunner | 1.44 | 4.33 |  |  |
| perfusion | copasi | 7.85 | 5.71 |  |  |
| perfusion | amici | 1.25 | 1.29 |  |  |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 1.07 | 0.911 | 0.167 |
| repressilator | roadrunner | 1.49 | 1.37 | 0.205 |
| repressilator | copasi | 2.24 | 2.69 | 0.388 |
| repressilator | amici | 4 | 4.02 | 0.552 |
| demo | sbmlsim-core | 0.331 | 0.0792 | 0.0507 |
| demo | roadrunner | 0.744 | 0.486 | 0.0866 |
| demo | copasi | 1.59 | 1.94 | 0.285 |
| demo | amici | 3.04 | 2.82 | 0.402 |
| midazolam | sbmlsim-core | 1.29 | 1.2 | 0.354 |
| midazolam | roadrunner | 2.43 | 2.13 | 0.363 |
| midazolam | copasi | 18.9 | 18.7 | 2.67 |
| midazolam | amici | 14.3 | 13.6 | 2.3 |
| hctz | sbmlsim-core | 1.69 | 1.45 | 0.392 |
| hctz | roadrunner | 2.85 | 2.47 | 0.38 |
| hctz | copasi | 17.8 | 17.5 | 2.46 |
| hctz | amici | 14.1 | 13.5 | 2.25 |
| perfusion | sbmlsim-core | 97.1 | 0.776 | 0.254 |
| perfusion | roadrunner | 138 | 0.976 | 0.231 |
| perfusion | copasi | 7.1e+04 | 426 | 76.5 |
| perfusion | amici | 1.92e+03 | 12.5 | 5.28 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 29.5 | 1.4 | 1.51 | 1.23 |
| repressilator | copasi | 82.3 | 2.09 | 2.95 | 2.33 |
| repressilator | amici | 38.1 | 3.73 | 4.41 | 3.31 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 14.6 | 2.25 | 6.14 | 1.71 |
| demo | copasi | 38.3 | 4.8 | 24.5 | 5.62 |
| demo | amici | 18.5 | 9.19 | 35.6 | 7.92 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 10.4 | 1.88 | 1.77 | 1.03 |
| midazolam | copasi | 89.5 | 14.7 | 15.5 | 7.55 |
| midazolam | amici | 19.9 | 11.1 | 11.3 | 6.5 |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 22.6 | 1.69 | 1.71 | 0.97 |
| hctz | copasi | 79.4 | 10.5 | 12.1 | 6.29 |
| hctz | amici | 24.6 | 8.37 | 9.35 | 5.75 |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner | 54.1 | 1.43 | 1.26 | 0.91 |
| perfusion | copasi | 295 | 732 | 549 | 301 |
| perfusion | amici | 47.1 | 19.7 | 16.1 | 20.8 |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 22.3 | 1.7 | 2.04 | 1.14 |
| **geometric mean of 5** | copasi | 92.1 | 16.3 | 23.7 | 11.3 |
| **geometric mean of 5** | amici | 27.7 | 9.11 | 12.2 | 7.27 |

### The agreement with sbmlsim-core

| model | engine | max rel. diff. | max abs. diff. |
|---|---|---:|---:|
| repressilator | sbmlsim-core | 0 |  |
| repressilator | roadrunner | 4.28e-12 |  |
| repressilator | copasi | 4.33e-09 |  |
| repressilator | amici | 3.70e-09 |  |
| demo | sbmlsim-core | 0 | 0 |
| demo | roadrunner | 0 | 0 |
| demo | copasi | 0 | 0 |
| demo | amici | 0 | 0 |
| midazolam | sbmlsim-core | 0 | 0 |
| midazolam | roadrunner | 1.70e-08 | 0 |
| midazolam | copasi | 2.52e-07 | 1.64e-23 |
| midazolam | amici | 2.56e-07 | 0 |
| hctz | sbmlsim-core | 0 | 0 |
| hctz | roadrunner | 1.20e-11 | 0 |
| hctz | copasi | 1.63e-08 | 2.32e-21 |
| hctz | amici | 1.63e-08 | 0 |
| perfusion | sbmlsim-core | 0 | 0 |
| perfusion | roadrunner | 7.49e-06 | 0 |
| perfusion | copasi | 7.81e-03 | 0 |
| perfusion | amici | 6.23e-06 | 0 |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0 (git 52deebfa with changes), sbmlsim 0.68.0 (git e06930f3), sbmlsim-core 0.67.0, libroadrunner 2.12.0.dev757, python-copasi 4.49.312, amici 1.2.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 5 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

- A cell is the median of the rounds of its model, each round the median of its timed calls: a round which was slow because the machine was doing something else moves a mean and not a median, which is why the tables report medians and no deviation.
- The table relative to sbmlsim-core is the median of an engine divided by the median of sbmlsim-core on the same model and measure, so sbmlsim-core is exactly 1, a number above it is that many times its time and a number below it is a cell it loses. The rows `geometric mean` are the geometric mean of those ratios over the models, the mean of ratios, which does not depend on which side is the reference (a number in brackets is the models of a mean over fewer of them). The ratios are what carries from one machine to another; the seconds of the tables above belong to this one.
- `load s` is `load_model` with the model already compiled, `first compile s` the first load of that model in this process, the one which compiles it (the LLJIT of roadrunner, the module of sbmlsim-core); the runtime of sbmlsim-core is created once per process, so only the first model of a run pays it in this column. AMICI is loaded from a cache which was warmed before the measurement, so its compilation from cold, minutes per model, is not measured, and COPASI, which compiles the model on every load, and OpenCOR, which converts the model to CellML and compiles it on every load, have the same measurement twice.
- `compile s` and `instantiate s` are the compilation of the SBML into the module of sbmlsim-core and its instantiation in the runtime, which `load s` of the other engines does not break out. They are no part of `load s` of the core either, which finds the module compiled (the engine keeps it per SBML and process), and they are part of its `first compile s`. For OpenCOR, `convert s` is the conversion of the SBML to CellML by sbml2cellml and `instantiate s` the load of the CellML in libOpenCOR with its instantiation, which compiles the code of the model; both are part of its `load s`.
- `simulate ms` is one `Simulator.simulate` at the defaults of `Simulator`, i.e. the tolerances a run has and not the tighter ones of the agreement below, which is measured in simulations of its own: every speed of this table is the speed of a run as a user gets it. `scan serial s` and `scan parallel s` are that simulation over the points of the scan on one worker and on the workers of the parallel scan below.
- The scan times are warm: every scan runs once before it is timed, so they exclude the pool of worker processes, which is kept per process and number of workers, the model every worker loads and compiles and the first batch of the threads of sbmlsim-core. A measurement which includes that first run is not the same measurement: it is several times larger for an engine whose parallel scan runs in worker processes, which carries the pool and one compilation of the model per worker, while sbmlsim-core, which starts no pool, pays only its own compilation there.
- The simulation of a model is its horizon with an equidistant output, which every engine computes alike (the steps of the integrator are each engine's own), in the time unit of the model: `repressilator` to 100 in 101 output times, its scan over `n` from 1.5 to 4.0; `demo` to 100 in 101 output times, its scan over `Km_A` from 0.5 to 2.0; `midazolam` to 1440 in 101 output times, its scan over `PODOSE_mid` from 5.0 to 100.0; `hctz` to 1440 in 101 output times, its scan over `PODOSE_hctz` from 5.0 to 100.0; `perfusion` to 60 in 101 output times, its scan over `Q_pump` from 0.0015 to 0.006. How much output a point has matters for the parallel scan of sbmlsim-core, see the workers of a parallel scan below.
- The workers of a parallel scan are 8 python processes for roadrunner, COPASI, AMICI and OpenCOR, which load the model in every worker, and for sbmlsim-core the threads of the engine inside one python process: `Simulator.run` hands the scan to the planner of sbmlsim-core, which integrates its points in batches on 8 threads of the engine (`scan_core.run_core`), so a run of the engine core starts no pool of processes at all and loads the model once. The two do not scale alike: a process runs the whole point, its integration and the python around it, while a thread of the engine integrates only and the one python process of the run assembles the result of every point itself, so the more output a point has, the less the threads gain.
- `max rel. diff.` and `max abs. diff.` are the agreement with sbmlsim-core at atol 1e-12 and rtol 1e-10: the largest difference of a column divided by the largest magnitude of that column in the core, and, for a column which is identically zero in the core, where a relative difference is undefined, the largest absolute difference. sbmlsim-core is the reference, COPASI is not bitwise reproducible across loads of a model.
- An empty cell is a measurement which was not made.

<!-- the end of the tables -->

## What the tables say

The run was made on the benchmark machine on 2026-12-03, pinned to the CPUs 120-127, after its wait for a quiet machine: the load average of the last minute was 13.5 when the measurement started and 1.4 when it ended (`docs/data/conditions.json`, and the load of every measurement in its environment), with sbmlsim at the head of develop (0.68.0, git e06930f3) and the newest release of every other package, see the line below the tables. An EPYC 7763 at the clocks of a loaded server is slower per core than the desktop of the earlier versions of this page, e.g. one simulation of HCTZ in sbmlsim-core 1.69 ms here and 1.30 ms there; the ratios against sbmlsim-core, which compare medians taken in the same turns, are the part which carries to another machine.

- **Over the models.** The geometric mean over the five models of the time relative to sbmlsim-core is 1.70 for roadrunner, 9.11 for AMICI and 16.3 for COPASI for one simulation, 2.04, 12.2 and 23.7 for a serial scan and 1.14, 7.27 and 11.3 for a parallel scan; sbmlsim-core is 1 in every measure. Loading an already compiled model is 22.3 for roadrunner, 27.7 for AMICI and 92.1 for COPASI.
- **Loading a model.** sbmlsim 0.68 loads a model without libsbml, so sbmlsim-core loads an already compiled model in a millisecond or two: HCTZ in 0.00228 s against 0.0517 s for roadrunner, 0.0563 s for AMICI and 0.181 s for COPASI, which compiles the model on every load, and the large model in 0.0266 s against 1.25 s for AMICI, 1.44 s for roadrunner and 7.85 s for COPASI. The first load of the large model, the one which compiles it, takes 0.266 s in sbmlsim-core and 4.33 s in roadrunner; AMICI's 1.29 s is the import of a model compiled into its cache before the run.
- **One simulation.** sbmlsim-core leads every model, by 1.4 to 2.3 times against roadrunner: the repressilator 1.07 ms against 1.49 ms, `demo` 0.331 ms against 0.744 ms, midazolam 1.29 ms against 2.43 ms, HCTZ 1.69 ms against 2.85 ms and the large model 97.1 ms against 138 ms. COPASI and AMICI take 2.1 to 15 times sbmlsim-core on the packaged models; on the large model AMICI takes 20 times and COPASI, whose LSODA factorizes a dense matrix of 919 states, 71 s, 732 times.
- **A serial scan.** sbmlsim-core runs the 1000 points of `demo` in 0.0792 s against roadrunner's 0.486 s, six times less, HCTZ in 1.45 s against 2.47 s and the 8 points of the large model in 0.776 s against 0.976 s: a serial scan of roadrunner runs point by point through python, while sbmlsim-core hands the points to the engine as batches.
- **A parallel scan.** On eight workers sbmlsim-core leads three models and roadrunner two by a few percent: `demo` 0.0507 s against 0.0866 s, the repressilator 0.167 s against 0.205 s and midazolam 0.354 s against 0.363 s, and HCTZ 0.392 s against roadrunner's 0.380 s and the large model 0.254 s against 0.231 s. roadrunner, COPASI and AMICI run eight worker processes, sbmlsim-core eight threads of its engine in one python process, which assembles every result itself; on the cores of this machine the processes catch up where the integration of a point is long.
- **The agreement with sbmlsim-core.** At atol 1e-12 and rtol 1e-10 roadrunner agrees with sbmlsim-core to 1.7e-08 relative or better on the packaged models (4.3e-12 on the repressilator, 1.2e-11 on HCTZ), COPASI and AMICI to 2.6e-07, and on `demo` every engine reproduces sbmlsim-core exactly. On the large model roadrunner and AMICI agree with sbmlsim-core to 7.5e-06 and 6.2e-06, while COPASI is at 7.8e-03, three orders of magnitude further away, a model to compare engine by engine before trusting a number. The criterion of the measurement JSON for two engines which agree, 2.7e-07 relative (`sbmlsim_compare.measurement.AGREEMENT_RTOL`), is the largest difference of the engines on the packaged models; agreeing with sbmlsim-core more closely is not the same as being more accurate, sbmlsim-core is the reference of the column, not the truth.

## The native paths and the Python bindings

Every engine above runs through Python: sbmlsim-core through its bindings and sbmlsim, roadrunner and AMICI through their bindings and sbmlsim-compare. The [native benchmark](native.md) measures the same simulation of every model on the native path of an engine as well, the raw speed of its Rust or C++ without Python: the Rust crates of sbmlsim-core, the C++ API of libroadrunner and the generated C++ of the model with the C++ runtime of AMICI. A native path is proven to do the work of its Python path: it agrees with it bit for bit on the output of the simulation (the C++ path of AMICI on every call into AMICI), on the same build of the engine. COPASI has no native path, see [COPASI](native.md#copasi).

The overhead of the bindings is the time of the Python path over the time of the native path of the same engine on the same model and phase (`Python ÷ native`) and what the Python path adds (`Python − native`, in milliseconds), and the second table puts every path relative to sbmlsim-core native, the Rust path, which is exactly 1. The tables and the figures are written from the committed measurement JSON of the native benchmark ([`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native)) by `python -m sbmlsim_compare report <measurements> --native-page docs/benchmarks.md --native-figure docs/images/benchmarks/native.svg`.

The first figure is one simulation of every model on the native path of every engine (a hollow dot) and through its Python bindings (a filled dot of the same colour), on a logarithmic axis, so the distance of the two dots is the overhead of the bindings; the second is the geometric mean over the models of the overhead of the load and of one simulation, and of every path relative to sbmlsim-core native (Rust), which is 1.

![One simulation of every model: the native path and the Python bindings of every engine](images/benchmarks/native.svg)

![The geometric means of the overhead of the bindings and of every path relative to sbmlsim-core native](images/benchmarks/native-means.svg)

What the tables say, for the run of the tables above (the same machine, CPUs and day):

- **One simulation.** The Python layer adds about half a millisecond per simulation to sbmlsim-core (median 0.46 ms) and to roadrunner (0.47 ms) and 1.4 ms to AMICI, whose executor fires the events of a model in Python and reads its states and expressions back per row. On a small model that is most of the time: `demo` runs in 0.025 ms in the Rust of sbmlsim-core and 0.268 ms through sbmlsim, 10.7 times. On the large model it vanishes: 1.07 times for sbmlsim-core, and roadrunner and AMICI within the spread of the medians (0.99 and 0.97, both paths of each bitwise the same work). The geometric mean of the overhead is 2.12 for sbmlsim-core, 1.51 for roadrunner and 1.33 for AMICI, the order of how much work their native paths do per call.
- **The raw speed.** Native against native, the Rust of sbmlsim-core simulates fastest on every model: roadrunner's C++ takes 1.41 to 9.9 times its time (1.94 on HCTZ, 1.49 on the large model) and AMICI's C++ 3.6 to 64 times (9.8 on HCTZ, 10.8 on the large model). Even through its bindings sbmlsim-core is faster than roadrunner's C++ on HCTZ, midazolam and the large model, and level with it on the repressilator (1.01 ms against 1.00 ms).
- **Loading a model.** The load is each package's own model set-up and not one operation of the engines: sbmlsim-core through sbmlsim takes 2.9 to 8.5 times the instantiation of its compiled module (0.46 to 20.9 ms), roadrunner 1.5 to 5.1 times the load of its C++ API from the cache of its JIT, where sbmlsim-compare reads the symbols and the units of the model (it adds 0.90 s to the 0.48 s of the large model), and AMICI thousands of times the creation of its generated model, which the C++ path has linked in, while the Python path imports the extension of the model and sbmlsim-compare reads and transforms its SBML to find it in the cache.

<!-- the native paths and the Python bindings, written by `report --native-page` -->

### The overhead of the Python bindings

| model | engine | native | load native ms | load Python ms | load Python ÷ native | load Python − native ms | simulate native ms | simulate Python ms | simulate Python ÷ native | simulate Python − native ms |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| demo | sbmlsim-core | Rust | 0.12 | 1.02 | 8.47 | 0.896 | 0.025 | 0.268 | 10.7 | 0.243 |
| demo | roadrunner | C++ | 3.67 | 18.8 | 5.12 | 15.1 | 0.248 | 0.708 | 2.86 | 0.46 |
| demo | amici | C++ | 0.00507 | 23.3 | 4.6e+03 | 23.3 | 1.61 | 2.89 | 1.8 | 1.28 |
| hctz | sbmlsim-core | Rust | 0.381 | 1.54 | 4.05 | 1.16 | 1.07 | 1.53 | 1.43 | 0.46 |
| hctz | roadrunner | C++ | 19.1 | 47.9 | 2.51 | 28.8 | 2.07 | 2.7 | 1.31 | 0.637 |
| hctz | amici | C++ | 0.0196 | 52.4 | 2.68e+03 | 52.3 | 10.5 | 12.9 | 1.23 | 2.4 |
| midazolam | sbmlsim-core | Rust | 0.418 | 1.19 | 2.85 | 0.772 | 0.625 | 1.14 | 1.82 | 0.511 |
| midazolam | roadrunner | C++ | 10.5 | 16.2 | 1.54 | 5.7 | 1.57 | 2.24 | 1.43 | 0.673 |
| midazolam | amici | C++ | 0.0172 | 33.2 | 1.93e+03 | 33.2 | 9.87 | 12.4 | 1.25 | 2.52 |
| perfusion | sbmlsim-core | Rust | 4.56 | 20.9 | 4.59 | 16.3 | 83.6 | 89.4 | 1.07 | 5.74 |
| perfusion | roadrunner | C++ | 477 | 1.38e+03 | 2.89 | 901 | 125 | 123 | 0.991 | -1.17 |
| perfusion | amici | C++ | 0.0621 | 1.2e+03 | 1.94e+04 | 1.2e+03 | 900 | 870 | 0.966 | -30.7 |
| repressilator | sbmlsim-core | Rust | 0.156 | 0.458 | 2.94 | 0.302 | 0.708 | 1.01 | 1.43 | 0.301 |
| repressilator | roadrunner | C++ | 4.3 | 20.8 | 4.83 | 16.5 | 1 | 1.47 | 1.47 | 0.471 |
| repressilator | amici | C++ | 0.00794 | 25.3 | 3.18e+03 | 25.3 | 2.54 | 3.95 | 1.55 | 1.41 |
| **mean of 5** | sbmlsim-core | Rust |  |  | 4.21 | 0.896 |  |  | 2.12 | 0.46 |
| **mean of 5** | roadrunner | C++ |  |  | 3.08 | 16.5 |  |  | 1.51 | 0.471 |
| **mean of 5** | amici | C++ |  |  | 4.3e+03 | 33.2 |  |  | 1.33 | 1.41 |

### Relative to sbmlsim-core native

| model | engine | path | load | simulate |
|---|---|---|---:|---:|
| demo | sbmlsim-core | Rust | 1 | 1 |
| demo | sbmlsim-core | Python | 8.47 | 10.7 |
| demo | roadrunner | C++ | 30.6 | 9.9 |
| demo | roadrunner | Python | 157 | 28.3 |
| demo | amici | C++ | 0.0423 | 64.2 |
| demo | amici | Python | 194 | 115 |
| hctz | sbmlsim-core | Rust | 1 | 1 |
| hctz | sbmlsim-core | Python | 4.05 | 1.43 |
| hctz | roadrunner | C++ | 50.1 | 1.94 |
| hctz | roadrunner | Python | 126 | 2.54 |
| hctz | amici | C++ | 0.0513 | 9.84 |
| hctz | amici | Python | 137 | 12.1 |
| midazolam | sbmlsim-core | Rust | 1 | 1 |
| midazolam | sbmlsim-core | Python | 2.85 | 1.82 |
| midazolam | roadrunner | C++ | 25.1 | 2.51 |
| midazolam | roadrunner | Python | 38.7 | 3.58 |
| midazolam | amici | C++ | 0.0411 | 15.8 |
| midazolam | amici | Python | 79.6 | 19.8 |
| perfusion | sbmlsim-core | Rust | 1 | 1 |
| perfusion | sbmlsim-core | Python | 4.59 | 1.07 |
| perfusion | roadrunner | C++ | 105 | 1.49 |
| perfusion | roadrunner | Python | 302 | 1.48 |
| perfusion | amici | C++ | 0.0136 | 10.8 |
| perfusion | amici | Python | 264 | 10.4 |
| repressilator | sbmlsim-core | Rust | 1 | 1 |
| repressilator | sbmlsim-core | Python | 2.94 | 1.43 |
| repressilator | roadrunner | C++ | 27.6 | 1.41 |
| repressilator | roadrunner | Python | 133 | 2.08 |
| repressilator | amici | C++ | 0.0509 | 3.59 |
| repressilator | amici | Python | 162 | 5.58 |
| **geometric mean of 5** | sbmlsim-core | Rust | 1 | 1 |
| **geometric mean of 5** | sbmlsim-core | Python | 4.21 | 2.12 |
| **geometric mean of 5** | roadrunner | C++ | 40.6 | 2.52 |
| **geometric mean of 5** | roadrunner | Python | 125 | 3.8 |
| **geometric mean of 5** | amici | C++ | 0.0362 | 13.1 |
| **geometric mean of 5** | amici | Python | 156 | 17.4 |

- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI. COPASI has no native path, see [Native benchmarks](native.md#copasi).
- `load` is a compiled model made ready to simulate: `load_model` of the engine on the Python path, which finds the model compiled, and on the native path the instantiation of the compiled module (sbmlsim-core), the load from the cache of the JIT (roadrunner) and the creation of the generated model (AMICI). `simulate` is the timed simulation of the model, at the settings of a run.
- `Python ÷ native` is the overhead of the bindings, how many times the native time the Python path takes, and `Python − native` what they add per call in milliseconds. The rows `mean` are the geometric mean of the ratios over the models, the mean of ratios, and the median of the differences.
- The second table puts every path of every engine relative to sbmlsim-core native (Rust) on the same model and phase, which is exactly 1; its rows `geometric mean` are the geometric mean over the models.
- A pair enters only when its native path agreed with its Python path bit for bit, the proof that both ran the same build on the same work (`agreement.python` of the native measurement, written by `native check`).

<!-- the end of the native paths -->

## The releases and the development heads

The tables above are the newest releases of the engines, the headline of this page and of the weekly run. The workflow `benchmark` measures the heads of the development branches of the engines as well, started by hand with `engines: develop` (`gh-axi workflow run benchmark.yml --ref develop -f engines=develop`): sbmlsim-core at the head of its default branch, libroadrunner at the head of its branch `develop` and AMICI at the head of its default branch, each built from source on the benchmark machine with its native path from the same commit, and COPASI at its release. Such a run is published as a run of the benchmark with the `channel` `develop` (`run.json`), which the [dashboard](dashboard/?run=benchmark-develop&tab=timings&timing=overhead) shows next to the latest run of the releases, and its measurements are committed to [`docs/data/develop`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/develop) (`scripts/benchmark/page.py OUT --develop DEVELOP`), from which the tables below are written; every measurement records the commit of every engine it ran (`environment.sources`, and the version of the engine with its commit). The question they answer is what the next releases change: a ratio which moves between the two columns is a change of an engine, measured the same way on the same machine.

<!-- the releases and the development heads, written by `scripts/benchmark/page.py` -->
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

## The width of the output grid

The measurements of this section were made with sbmlsim 0.59 and its own engines, before the benchmark moved into this package; the command is the one which measures it now.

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

`results/` is ignored by the repository, so the files do not turn up as changes of a checkout. The method is the one of a microbenchmark: the simulations of a cell are timed `--repetitions` times after three untimed ones (`WARMUPS` of the module), that is one round whose median is its time, and the cell is the median of `--rounds` such rounds; the engines of a model take turns within a round, so the machine treats them alike, and a model is measured on its own with the points and rounds it carries. A scan is seconds rather than milliseconds, so it runs once before the timed runs and then once per round. The agreement is measured in simulations of its own at atol 1e-12 and rtol 1e-10, where the engines agree, see [Comparing the engines](https://matthiaskoenig.github.io/sbmlsim/simulation/#comparing-the-engines), while every speed of the table is measured at the defaults of `Simulator`, i.e. at the tolerances of a run. Pin the process to a fixed set of cores, as the runs of this page did, if you want numbers which compare across runs, and read the ratios rather than the seconds if you want to compare with the tables above: the medians survive a machine which is busy now and then, and the ratios survive a machine which is slower than this one throughout.
