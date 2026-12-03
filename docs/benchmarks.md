# Benchmarks

The benchmark measures four engines: [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the Rust engine of sbmlsim compiled to WebAssembly, which runs through the simulator of sbmlsim, and roadrunner, COPASI and AMICI, which run through the simulator of sbmlsim-compare on the same plans, see [The engines](engines.md). This page is what each of them costs and how closely each agrees with sbmlsim-core. `sbmlsim_compare.benchmark` loads, simulates and scans four packaged models of sbmlsim and one large model in every engine which is installed, compares the results with sbmlsim-core and writes the [measurement JSON](measurement.md) of the run (corpus `benchmark`), from which the tables and the figures of this page are written.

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
# 4. the engine benchmark and the native benchmark, pinned to one hardware thread of eight cores
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare.benchmark --workers 8 --measurements results/benchmark
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native python results/tasks --out results/native
taskset -c 120-127 native/rust/target/release/sbmlsim-compare-native --out results/native results/tasks
taskset -c 120-127 native/cpp/build/sbmlsim-compare-cpp --out results/native results/tasks
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native amici results/tasks --out results/native
uv run --no-sync python -m sbmlsim_compare native check results/native --tasks results/tasks --engines core roadrunner amici
# 5. the tables of this page and its figures, from the measurement JSON
uv run --no-sync python -m sbmlsim_compare report results/benchmark \
    --benchmark-page docs/benchmarks.md --figure docs/images/benchmarks/engines.svg
uv run --no-sync python -m sbmlsim_compare report results/native \
    --native-page docs/benchmarks.md --native-figure docs/images/benchmarks/native.svg
```

`scripts/benchmark/run.sh results` is steps 1 to 4 (the native tasks written before the wait, the harnesses of AMICI built before they are timed), with the settings of its header (`BENCHMARK_CPUS`, `BENCHMARK_MAX_LOAD`, `BENCHMARK_TIMEOUT`, `SBMLSIM_BRANCH`); a run whose machine does not become quiet within six hours measures nothing and fails with the exit code 75. Every measurement records the exact versions it ran with (`environment.packages` and `environment.sources`, the commit of a package installed from a repository, the tag and commit of the crates of the Rust path, the commit of libroadrunner of the C++ path), the CPUs it was pinned to and the load of the machine (`environment.machine.affinity` and `load`); `results/uv.lock` and `results/Cargo.lock` are the whole environment. Step 5 is the update of this page from a run, the measurements committed to [`docs/data/benchmarks`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/benchmarks) and [`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native) by a pull request, so the page is always the tables and figures of committed data.

**The machine.** `hu-gpu`: two AMD EPYC 7763 (64 cores and 128 hardware threads each, 256 in all, two NUMA nodes) with 2 TB of memory, Ubuntu 24.04, the frequency governor `schedutil`. It is shared with other work and has no CPU reserved for the benchmark, which needs root: the run pins itself to one hardware thread of each of eight cores of the second socket (`120-127`) and waits until those CPUs and their siblings (`248-255`) are idle (at most 5 % busy over 30 seconds) and the load average of the last minute is at most 32, an eighth of the hardware threads, and the conditions it measured with are written beside the measurements (`conditions.json` before, `after.json` after). A disturbance after the start moves a round, and the median of the rounds of a cell, below, keeps it out.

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
| repressilator | sbmlsim-core | 0.0176 | 0.0339 | 0.000921 | 0.000245 |
| repressilator | roadrunner | 0.0226 | 0.0487 |  |  |
| repressilator | copasi | 0.0586 | 0.0594 |  |  |
| repressilator | amici | 0.0282 | 0.0426 |  |  |
| demo | sbmlsim-core | 0.0207 | 0.0249 | 0.00151 | 0.000271 |
| demo | roadrunner | 0.0248 | 0.0546 |  |  |
| demo | copasi | 0.055 | 0.0569 |  |  |
| demo | amici | 0.0295 | 0.0303 |  |  |
| midazolam | sbmlsim-core | 0.00944 | 0.0449 | 0.0124 | 0.00162 |
| midazolam | roadrunner | 0.0216 | 0.162 |  |  |
| midazolam | copasi | 0.128 | 0.112 |  |  |
| midazolam | amici | 0.0361 | 0.0324 |  |  |
| hctz | sbmlsim-core | 0.0117 | 0.0526 | 0.00645 | 0.000777 |
| hctz | roadrunner | 0.0492 | 0.159 |  |  |
| hctz | copasi | 0.177 | 0.169 |  |  |
| hctz | amici | 0.0534 | 0.053 |  |  |
| perfusion | sbmlsim-core | 0.173 | 3.37 | 0.312 | 0.0108 |
| perfusion | roadrunner | 1.22 | 2.97 |  |  |
| perfusion | copasi | 5.36 | 4.12 |  |  |
| perfusion | amici | 1.1 | 1.16 |  |  |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 1.02 | 0.851 | 0.279 |
| repressilator | roadrunner | 1.52 | 1.56 | 0.303 |
| repressilator | copasi | 2.39 | 2.55 | 0.63 |
| repressilator | amici | 4.26 | 4.28 | 0.88 |
| demo | sbmlsim-core | 0.394 | 0.0515 | 0.0424 |
| demo | roadrunner | 0.766 | 0.318 | 0.1 |
| demo | copasi | 1.58 | 1.67 | 0.38 |
| demo | amici | 3.16 | 2.77 | 0.558 |
| midazolam | sbmlsim-core | 1.98 | 1.35 | 0.33 |
| midazolam | roadrunner | 3.6 | 2.12 | 0.438 |
| midazolam | copasi | 29.9 | 19 | 3.62 |
| midazolam | amici | 25.3 | 17.8 | 3.15 |
| hctz | sbmlsim-core | 1.3 | 0.908 | 0.332 |
| hctz | roadrunner | 2.22 | 1.87 | 0.497 |
| hctz | copasi | 14.2 | 14.3 | 3.11 |
| hctz | amici | 13.2 | 13.9 | 3.18 |
| perfusion | sbmlsim-core | 65.9 | 0.469 | 0.191 |
| perfusion | roadrunner | 102 | 0.746 | 0.257 |
| perfusion | copasi | 6.04e+04 | 390 | 87.3 |
| perfusion | amici | 1.2e+03 | 7.84 | 3.32 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 1.28 | 1.49 | 1.83 | 1.09 |
| repressilator | copasi | 3.34 | 2.35 | 3 | 2.26 |
| repressilator | amici | 1.6 | 4.19 | 5.04 | 3.16 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 1.2 | 1.95 | 6.18 | 2.37 |
| demo | copasi | 2.66 | 4.02 | 32.4 | 8.97 |
| demo | amici | 1.43 | 8.02 | 53.8 | 13.2 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 2.29 | 1.82 | 1.57 | 1.33 |
| midazolam | copasi | 13.5 | 15.1 | 14.1 | 11 |
| midazolam | amici | 3.82 | 12.8 | 13.2 | 9.56 |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 4.2 | 1.71 | 2.07 | 1.5 |
| hctz | copasi | 15.1 | 10.9 | 15.8 | 9.37 |
| hctz | amici | 4.56 | 10.2 | 15.4 | 9.58 |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner | 7.04 | 1.55 | 1.59 | 1.34 |
| perfusion | copasi | 31.1 | 916 | 832 | 457 |
| perfusion | amici | 6.35 | 18.2 | 16.7 | 17.4 |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 2.53 | 1.69 | 2.26 | 1.47 |
| **geometric mean of 5** | copasi | 8.92 | 17 | 28.2 | 15.7 |
| **geometric mean of 5** | amici | 3.03 | 9.56 | 15.6 | 9.21 |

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
| hctz | copasi | 1.63e-08 | 4.88e-22 |
| hctz | amici | 1.63e-08 | 0 |
| perfusion | sbmlsim-core | 0 | 0 |
| perfusion | roadrunner | 7.49e-06 | 0 |
| perfusion | copasi | 1.10e-02 | 0 |
| perfusion | amici | 6.23e-06 | 0 |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0 (git 0bf048de with changes), sbmlsim 0.59.1 (git b31b9a00), sbmlsim-core 0.51.0, libroadrunner 2.12.0.dev742, python-copasi 4.48.311, amici 1.2.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 5 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

- A cell is the median of the rounds of its model, each round the median of its timed calls: a round which was slow because the machine was doing something else moves a mean and not a median, which is why the tables report medians and no deviation.
- The table relative to sbmlsim-core is the median of an engine divided by the median of sbmlsim-core on the same model and measure, so sbmlsim-core is exactly 1, a number above it is that many times its time and a number below it is a cell it loses. The rows `geometric mean` are the geometric mean of those ratios over the models, the mean of ratios, which does not depend on which side is the reference (a number in brackets is the models of a mean over fewer of them). The ratios are what carries from one machine to another; the seconds of the tables above belong to this one.
- `load s` is `load_model` with the model already compiled, `first compile s` the first load of that model in this process, the one which compiles it (the LLJIT of roadrunner, the module of sbmlsim-core); the runtime of sbmlsim-core is created once per process, so only the first model of a run pays it in this column. AMICI is loaded from a cache which was warmed before the measurement, so its compilation from cold, minutes per model, is not measured, and COPASI, which compiles the model on every load, has the same measurement twice.
- `compile s` and `instantiate s` are the compilation of the SBML into the module of sbmlsim-core and its instantiation in the runtime, which `load s` of the other engines does not break out. They are no part of `load s` of the core either, which finds the module compiled (the engine keeps it per SBML and process), and they are part of its `first compile s`.
- `simulate ms` is one `Simulator.simulate` at the defaults of `Simulator`, i.e. the tolerances a run has and not the tighter ones of the agreement below, which is measured in simulations of its own: every speed of this table is the speed of a run as a user gets it. `scan serial s` and `scan parallel s` are that simulation over the points of the scan on one worker and on the workers of the parallel scan below.
- The scan times are warm: every scan runs once before it is timed, so they exclude the pool of worker processes, which is kept per process and number of workers, the model every worker loads and compiles and the first batch of the threads of sbmlsim-core. A measurement which includes that first run is not the same measurement: it is several times larger for an engine whose parallel scan runs in worker processes, which carries the pool and one compilation of the model per worker, while sbmlsim-core, which starts no pool, pays only its own compilation there.
- The simulation of a model is its horizon with an equidistant output, which every engine computes alike (the steps of the integrator are each engine's own), in the time unit of the model: `repressilator` to 100 in 101 output times, its scan over `n` from 1.5 to 4.0; `demo` to 100 in 101 output times, its scan over `Km_A` from 0.5 to 2.0; `midazolam` to 1440 in 101 output times, its scan over `PODOSE_mid` from 5.0 to 100.0; `hctz` to 1440 in 101 output times, its scan over `PODOSE_hctz` from 5.0 to 100.0; `perfusion` to 60 in 101 output times, its scan over `Q_pump` from 0.0015 to 0.006. How much output a point has matters for the parallel scan of sbmlsim-core, see the workers of a parallel scan below.
- The workers of a parallel scan are 8 python processes for roadrunner, COPASI and AMICI, which load the model in every worker, and for sbmlsim-core the threads of the engine inside one python process: `Simulator.run` hands the scan to the planner of sbmlsim-core, which integrates its points in batches on 8 threads of the engine (`scan_core.run_core`), so a run of the engine core starts no pool of processes at all and loads the model once. The two do not scale alike: a process runs the whole point, its integration and the python around it, while a thread of the engine integrates only and the one python process of the run assembles the result of every point itself, so the more output a point has, the less the threads gain.
- `max rel. diff.` and `max abs. diff.` are the agreement with sbmlsim-core at atol 1e-12 and rtol 1e-10: the largest difference of a column divided by the largest magnitude of that column in the core, and, for a column which is identically zero in the core, where a relative difference is undefined, the largest absolute difference. sbmlsim-core is the reference, COPASI is not bitwise reproducible across loads of a model.
- An empty cell is a measurement which was not made.

<!-- the end of the tables -->

## What the tables say

The run was made on a desktop which other jobs shared (a load of 3 to 10 of other processes on the 20 hardware threads), so the seconds are slower than on an idle machine, e.g. one simulation of the repressilator in sbmlsim-core 1.02 ms here and 0.563 ms in the earlier measurement of this page on an idle one; the ratios against sbmlsim-core, which compare medians taken in the same turns, are the part to read.

- **Over the models.** The geometric mean over the five models of the time relative to sbmlsim-core is 1.69 for roadrunner, 9.56 for AMICI and 17 for COPASI for one simulation, 2.26, 15.6 and 28.2 for a serial scan and 1.47, 9.21 and 15.7 for a parallel scan; sbmlsim-core is 1 in every measure. Loading an already compiled model is 2.53 for roadrunner, 3.03 for AMICI and 8.92 for COPASI.
- **Loading a model.** sbmlsim-core loads an already compiled model fastest everywhere: HCTZ in 0.0117 s against 0.0492 s for roadrunner, 0.0534 s for AMICI and 0.177 s for COPASI, which compiles the model on every load, and the large model in 0.173 s against 1.10 s for AMICI, 1.22 s for roadrunner and 5.36 s for COPASI. The first load of the large model, the one which compiles it, takes 2.97 s in roadrunner and 3.37 s in sbmlsim-core; AMICI's 1.16 s is the import of a model compiled into its cache before the run.
- **One simulation.** sbmlsim-core leads every model, by 1.5 to 1.9 times against roadrunner: the repressilator 1.02 ms against 1.52 ms, `demo` 0.394 ms against 0.766 ms, midazolam 1.98 ms against 3.60 ms, HCTZ 1.30 ms against 2.22 ms and the large model 65.9 ms against 102 ms. COPASI and AMICI take 2.3 to 15 times sbmlsim-core on the packaged models; on the large model AMICI takes 18 times and COPASI, whose LSODA factorizes a dense matrix of 919 states, 60 s, 916 times.
- **A serial scan.** sbmlsim-core runs the 1000 points of `demo` in 0.0515 s against roadrunner's 0.318 s, six times less, HCTZ in 0.908 s against 1.87 s and the 8 points of the large model in 0.469 s against 0.746 s: a serial scan of roadrunner runs point by point through python, while sbmlsim-core hands the points to the engine as batches.
- **A parallel scan.** On eight workers sbmlsim-core takes all five models: `demo` 0.0424 s against 0.100 s, midazolam 0.330 s against 0.438 s, HCTZ 0.332 s against 0.497 s and the large model 0.191 s against 0.257 s; the closest is the repressilator, 0.279 s against 0.303 s. roadrunner, COPASI and AMICI run eight worker processes, sbmlsim-core eight threads of its engine in one python process, which assembles every result itself.
- **The agreement with sbmlsim-core.** At atol 1e-12 and rtol 1e-10 roadrunner agrees with sbmlsim-core to 1.7e-08 relative or better on the packaged models (4.3e-12 on the repressilator, 1.2e-11 on HCTZ), COPASI and AMICI to 2.6e-07, and on `demo` every engine reproduces sbmlsim-core exactly. On the large model roadrunner and AMICI agree with sbmlsim-core to 7.5e-06 and 6.2e-06, while COPASI is at 1.1e-02, three orders of magnitude further away, a model to compare engine by engine before trusting a number. The criterion of the measurement JSON for two engines which agree, 2.7e-07 relative (`sbmlsim_compare.measurement.AGREEMENT_RTOL`), is the largest difference of the engines on the packaged models; agreeing with sbmlsim-core more closely is not the same as being more accurate, sbmlsim-core is the reference of the column, not the truth.

## The native paths and the Python bindings

Every engine above runs through Python: sbmlsim-core through its bindings and sbmlsim, roadrunner and AMICI through their bindings and sbmlsim-compare. The [native benchmark](native.md) measures the same simulation of every model on the native path of an engine as well, the raw speed of its Rust or C++ without Python: the Rust crates of sbmlsim-core, the C++ API of libroadrunner and the generated C++ of the model with the C++ runtime of AMICI. A native path is proven to do the work of its Python path: it agrees with it bit for bit on the output of the simulation (the C++ path of AMICI on every call into AMICI), on the same build of the engine. COPASI has no native path, see [COPASI](native.md#copasi).

The overhead of the bindings is the time of the Python path over the time of the native path of the same engine on the same model and phase (`Python ÷ native`) and what the Python path adds (`Python − native`, in milliseconds), and the second table puts every path relative to sbmlsim-core native, the Rust path, which is exactly 1. The tables and the figures are written from the committed measurement JSON of the native benchmark ([`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native)) by `python -m sbmlsim_compare report <measurements> --native-page docs/benchmarks.md --native-figure docs/images/benchmarks/native.svg`.

<!-- the native paths and the Python bindings, written by `report --native-page` -->

The tables are written by the first measurement on the machine of the benchmark, see [The run](#the-run).

<!-- the end of the native paths -->

## The sparse solver of roadrunner

The measurements of this section were made with sbmlsim 0.59 and its own engines, before the benchmark moved into this package.

The factor of 28 above is worth its own measurement, since it is the difference between a page where roadrunner is last on large models and one where it is first. `linear_solver` and `jacobian` are settings of `Simulator`, so the four combinations are measured in one process on the perfusion model, each the median of three rounds:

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
