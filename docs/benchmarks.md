# Benchmarks

The benchmark measures five engines: [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the Rust engine of sbmlsim compiled to WebAssembly, which runs through the simulator of sbmlsim, and roadrunner, COPASI, AMICI and OpenCOR, which run through the simulator of sbmlsim-compare on the same plans, see [The engines](engines.md). This page is what each of them costs and how closely each agrees with sbmlsim-core. `sbmlsim_compare.benchmark` loads, simulates and scans four packaged models of sbmlsim and one large model in every engine which is installed, compares the results with sbmlsim-core and writes the [measurement JSON](measurement.md) of the run (corpus `benchmark`), from which the tables and the figures of this page are written.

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

Then a figure per model, a panel per measure and a row per engine, on a logarithmic axis of its own. The upper row of panels is the time of a cell, its ticks in µs, ms or s, the lower row the same cell relative to sbmlsim-core on the same model and measure, its ticks in multiples, with sbmlsim-core at 1× on the dashed line. The engines are named in the first panel of a row, which the panels right of it share. The dot of an engine is the median of its rounds, the same number the tables below carry, so a figure is the shape of a comparison and the tables are its digits. A dot and not a bar, because a bar on a logarithmic axis encodes its length as the logarithm of its value, and the engine of every row is named beside it, so a mark is never told apart by its colour alone. The colours are the palette of the site (`sbmlsim_compare.palette`, the light values of the [dashboard](dashboard/)), so one engine is one colour on every page, and sbmlsim-core draws its own benchmark with the same colours: each has a contrast of at least 3:1 against the white of the figure, and the five stay apart under deuteranopia, protanopia and tritanopia.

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
| repressilator | sbmlsim-core | 0.00076 | 0.0075 | 0.00101 |  | 0.000308 |
| repressilator | roadrunner | 0.0225 | 0.0584 |  |  |  |
| repressilator | COPASI | 0.0626 | 0.0799 |  |  |  |
| repressilator | AMICI | 0.029 | 0.0297 |  |  |  |
| repressilator | OpenCOR | 0.0333 | 0.0974 |  | 0.000668 | 0.0146 |
| demo | sbmlsim-core | 0.00163 | 0.00951 | 0.00168 |  | 0.000311 |
| demo | roadrunner | 0.0205 | 0.0734 |  |  |  |
| demo | COPASI | 0.0537 | 0.0571 |  |  |  |
| demo | AMICI | 0.0256 | 0.0267 |  |  |  |
| demo | OpenCOR | 0.0308 | 0.0364 |  | 0.000573 | 0.0138 |
| midazolam | sbmlsim-core | 0.00211 | 0.018 | 0.00816 |  | 0.00103 |
| midazolam | roadrunner | 0.0208 | 0.218 |  |  |  |
| midazolam | COPASI | 0.175 | 0.157 |  |  |  |
| midazolam | AMICI | 0.0398 | 0.041 |  |  |  |
| midazolam | OpenCOR | 0.0943 | 0.0903 |  | 0.00287 | 0.0869 |
| hctz | sbmlsim-core | 0.00276 | 0.0183 | 0.00793 |  | 0.000795 |
| hctz | roadrunner | 0.0612 | 0.25 |  |  |  |
| hctz | COPASI | 0.211 | 0.212 |  |  |  |
| hctz | AMICI | 0.066 | 0.0633 |  |  |  |
| hctz | OpenCOR | 0.0805 | 0.0792 |  | 0.00353 | 0.0677 |
| perfusion | sbmlsim-core | 0.0287 | 0.341 | 0.357 |  | 0.0126 |
| perfusion | roadrunner | 1.65 | 4.58 |  |  |  |
| perfusion | COPASI | 8.95 | 6.2 |  |  |  |
| perfusion | AMICI | 1.4 | 1.29 |  |  |  |
| perfusion | OpenCOR | 3.08 | 2.63 |  | 0.0575 | 3.01 |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 1.17 | 1.03 | 0.19 |
| repressilator | roadrunner | 1.54 | 1.42 | 0.228 |
| repressilator | COPASI | 2.53 | 3.06 | 0.429 |
| repressilator | AMICI | 4.61 | 4.6 | 0.617 |
| repressilator | OpenCOR | 1.35 | 1.45 | 0.225 |
| demo | sbmlsim-core | 0.264 | 0.0637 | 0.0546 |
| demo | roadrunner | 0.609 | 0.386 | 0.0782 |
| demo | COPASI | 1.57 | 2.07 | 0.32 |
| demo | AMICI | 3.07 | 2.99 | 0.448 |
| demo | OpenCOR | 0.612 | 0.61 | 0.11 |
| midazolam | sbmlsim-core | 1.31 | 1.21 | 0.398 |
| midazolam | roadrunner | 2.55 | 2.08 | 0.394 |
| midazolam | COPASI | 21.7 | 19.9 | 3 |
| midazolam | AMICI | 16.1 | 14.3 | 2.7 |
| midazolam | OpenCOR | 3.89 | 3.33 | 0.562 |
| hctz | sbmlsim-core | 1.86 | 1.56 | 0.45 |
| hctz | roadrunner | 3.14 | 2.65 | 0.402 |
| hctz | COPASI | 21 | 19.5 | 2.71 |
| hctz | AMICI | 16.9 | 15.6 | 2.46 |
| hctz | OpenCOR | 3.91 | 3.39 | 0.498 |
| perfusion | sbmlsim-core | 105 | 0.858 | 1.69 |
| perfusion | roadrunner | 147 | 1.05 | 0.251 |
| perfusion | COPASI | 7.44e+04 | 451 | 80.5 |
| perfusion | AMICI | 1.79e+03 | 9.42 | 3.42 |
| perfusion | OpenCOR | 2.78e+03 | 21.1 | 4.47 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 29.6 | 1.32 | 1.37 | 1.2 |
| repressilator | COPASI | 82.4 | 2.16 | 2.96 | 2.26 |
| repressilator | AMICI | 38.1 | 3.94 | 4.45 | 3.25 |
| repressilator | OpenCOR | 43.8 | 1.15 | 1.41 | 1.18 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 12.6 | 2.31 | 6.06 | 1.43 |
| demo | COPASI | 32.9 | 5.95 | 32.5 | 5.85 |
| demo | AMICI | 15.6 | 11.6 | 47 | 8.21 |
| demo | OpenCOR | 18.8 | 2.32 | 9.58 | 2.01 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 9.85 | 1.95 | 1.72 | 0.991 |
| midazolam | COPASI | 83.1 | 16.5 | 16.4 | 7.55 |
| midazolam | AMICI | 18.9 | 12.2 | 11.8 | 6.79 |
| midazolam | OpenCOR | 44.7 | 2.97 | 2.75 | 1.41 |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 22.1 | 1.69 | 1.69 | 0.892 |
| hctz | COPASI | 76.2 | 11.3 | 12.5 | 6.03 |
| hctz | AMICI | 23.9 | 9.09 | 9.98 | 5.46 |
| hctz | OpenCOR | 29.1 | 2.1 | 2.17 | 1.11 |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner | 57.5 | 1.39 | 1.22 | 0.148 |
| perfusion | COPASI | 311 | 707 | 526 | 47.6 |
| perfusion | AMICI | 48.9 | 17 | 11 | 2.02 |
| perfusion | OpenCOR | 107 | 26.4 | 24.6 | 2.64 |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 21.6 | 1.69 | 1.97 | 0.742 |
| **geometric mean of 5** | COPASI | 88.2 | 17.6 | 25.3 | 7.79 |
| **geometric mean of 5** | AMICI | 26.5 | 9.72 | 12.2 | 4.57 |
| **geometric mean of 5** | OpenCOR | 40.9 | 3.38 | 4.56 | 1.58 |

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
| perfusion | roadrunner | 7.49e-06 | 0 |
| perfusion | COPASI | 7.81e-03 | 0 |
| perfusion | AMICI | 6.23e-06 | 0 |
| perfusion | OpenCOR | 2.89e-06 | 0 |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0 (git 26ad8f43 with changes), sbmlsim 0.69.7 (git 8e003c79), sbmlsim-core 0.69.3, libroadrunner 2.12.0.dev780, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261205.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 8 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

- A cell is the median of the rounds of its model, each round the median of its timed calls: a round which was slow because the machine was doing something else moves a mean and not a median, which is why the tables report medians and no deviation.
- The table relative to sbmlsim-core is the median of an engine divided by the median of sbmlsim-core on the same model and measure, so sbmlsim-core is exactly 1, a number above it is that many times its time and a number below it is a cell it loses. The rows `geometric mean` are the geometric mean of those ratios over the models, the mean of ratios, which does not depend on which side is the reference (a number in brackets is the models of a mean over fewer of them). The ratios are what carries from one machine to another; the seconds of the tables above belong to this one.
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

The tables and the figures of this page are run 47519774803 of the workflow `benchmark` measured on 2026-12-05 12:59 to 16:44 UTC, the run the [dashboard](dashboard/?run=benchmark) lists as measured at the same times, pinned to the CPUs 120-127 after its wait for a quiet machine: the load average of the last minute was 23.18 when the measurement started (`docs/data/conditions.json`) and 11.27 to 41.19 during its measurements (the load every measurement records, `environment.machine.load`). It measured sbmlsim 0.69.7 (git 8e003c79), sbmlsim-core 0.69.3, libroadrunner 2.12.0.dev780, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261205.0 and sbml2cellml 0.6.2 (`docs/data/engines.json`).

<!-- the end of the run of this page -->

sbmlsim is the head of its branch `develop` and every other package its newest release, see the line below the tables. An EPYC 7763 at the clocks of a loaded server is slower per core than the desktop of the earlier versions of this page, e.g. one simulation of HCTZ in sbmlsim-core 1.89 ms here and 1.30 ms there; the ratios against sbmlsim-core, which compare medians taken in the same turns, are the part which carries to another machine.

- **Over the models.** The geometric mean over the five models of the time relative to sbmlsim-core is 1.58 for roadrunner, 3.08 for OpenCOR, 9.41 for AMICI and 16.9 for COPASI for one simulation, 1.92, 4.13, 12.1 and 24.7 for a serial scan and 1.12, 2.46, 7.61 and 11.9 for a parallel scan; sbmlsim-core is 1 in every measure. Loading an already compiled model is 20.6 for roadrunner, 25.6 for AMICI, 40.1 for OpenCOR and 85.1 for COPASI.
- **Loading a model.** sbmlsim loads a model without libsbml, so sbmlsim-core loads an already compiled model in a millisecond or two: HCTZ in 0.00276 s against 0.0593 s for roadrunner, 0.0645 s for AMICI, 0.08 s for OpenCOR and 0.207 s for COPASI, which compiles the model on every load, and the large model in 0.0262 s against 1.28 s for AMICI, 1.44 s for roadrunner, 2.69 s for OpenCOR and 7.92 s for COPASI. The first load of the large model, the one which compiles it, takes 0.265 s in sbmlsim-core and 4.22 s in roadrunner; AMICI's 1.21 s is the import of a model compiled into its cache before the run. OpenCOR converts the model to CellML and compiles it on every load: the conversion by sbml2cellml is 0.0035 s of HCTZ and 0.05 s of the large model, the load of the CellML in libOpenCOR with its compilation 0.066 s and 2.6 s.
- **One simulation.** sbmlsim-core leads every model, by 1.3 to 1.9 times against roadrunner: the repressilator 1.36 ms against 1.75 ms, `demo` 0.323 ms against 0.622 ms, midazolam 1.29 ms against 2.33 ms, HCTZ 1.89 ms against 3.08 ms and the large model 107 ms against 144 ms. OpenCOR takes 1.1 to 2.6 times sbmlsim-core on the packaged models (HCTZ 3.54 ms) and 26 times on the large model (2.75 s), whose 839 species CVODE of libOpenCOR integrates with a dense linear solver; COPASI and AMICI take 2.3 to 17 times sbmlsim-core on the packaged models, and on the large model AMICI takes 20 times and COPASI, whose LSODA factorizes a dense matrix of 919 states, 73 s, 685 times.
- **A serial scan.** sbmlsim-core runs the 1000 points of `demo` in 0.0767 s against roadrunner's 0.364 s and OpenCOR's 0.48 s, HCTZ in 1.61 s against 2.67 s and 3.14 s and the 8 points of the large model in 0.853 s against 1.12 s and 23.6 s: a serial scan of the other engines runs point by point through python, while sbmlsim-core hands the points to the engine as batches.
- **A parallel scan.** On eight workers sbmlsim-core leads four models and roadrunner one by a few percent: `demo` 0.0483 s against 0.0708 s, the repressilator 0.276 s against 0.305 s, midazolam 0.597 s against 0.663 s and the large model 0.23 s against 0.238 s, and HCTZ 0.397 s against roadrunner's 0.375 s. roadrunner, COPASI, AMICI and OpenCOR run eight worker processes, sbmlsim-core eight threads of its engine in one python process, which assembles every result itself; on the cores of this machine the processes catch up where the integration of a point is long.
- **The agreement with sbmlsim-core.** At atol 1e-12 and rtol 1e-10 roadrunner agrees with sbmlsim-core to 1.7e-08 relative or better on the packaged models (4.3e-12 on the repressilator, 1.2e-11 on HCTZ), OpenCOR to 7.9e-08 (1.7e-10 on the repressilator, 5.5e-11 on HCTZ), COPASI and AMICI to 2.6e-07, and on `demo` every engine reproduces sbmlsim-core exactly. On the large model roadrunner, AMICI and OpenCOR agree with sbmlsim-core to 7.5e-06, 6.2e-06 and 2.9e-06, while COPASI is at 7.8e-03, three orders of magnitude further away, a model to compare engine by engine before trusting a number. The criterion of the measurement JSON for two engines which agree, 2.7e-07 relative (`sbmlsim_compare.measurement.AGREEMENT_RTOL`), is the largest difference of the engines on the packaged models; agreeing with sbmlsim-core more closely is not the same as being more accurate, sbmlsim-core is the reference of the column, not the truth.

## The native paths and the Python bindings

Every engine above runs through Python: sbmlsim-core through its bindings and sbmlsim, roadrunner, AMICI and OpenCOR through their bindings and sbmlsim-compare. The [native benchmark](native.md) measures the same simulation of every model on the native path of an engine as well, the raw speed of its Rust or C++ without Python: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI and the C++ library of libOpenCOR. A native path is proven to do the work of its Python path: it agrees with it bit for bit on the output of the simulation (the C++ path of AMICI on every call into AMICI, the C++ path of OpenCOR on the requested SBML rows and columns), on the same build of the engine. The C++ path of OpenCOR reads the CellML its Python path converted, so its load is the load of the CellML in libOpenCOR (`instantiate`) on both paths and the conversion by sbml2cellml is no part of the comparison; the tables below put its Python path against its C++ path as they do for the others. COPASI has no native path, see [COPASI](native.md#copasi).

The overhead of the bindings is the time of the Python path over the time of the native path of the same engine on the same model and phase (`Python ÷ native`) and what the Python path adds (`Python − native`, in milliseconds), of one simulation and of the load, and the last table puts every path relative to sbmlsim-core native, the Rust path, which is exactly 1. The tables and the figures are written from the committed measurement JSON of the native benchmark ([`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native)) by `python -m sbmlsim_compare report <measurements> --native-page docs/benchmarks.md --native-figure docs/images/benchmarks/native.svg`.

The first figure is one simulation of every model on the native path of every engine (a hollow dot) and through its Python bindings (a filled dot of the same colour), on a logarithmic axis, so the distance of the two dots is the overhead of the bindings; the second is the geometric mean over the models of the overhead of the load and of one simulation, and of every path relative to sbmlsim-core native (Rust), which is 1×.

[![One simulation of every model in every engine with a native path: the time of the native path (hollow) and of the Python path (filled)](images/benchmarks/native.svg)](images/benchmarks/native.svg)

[![The geometric means over the models of the overhead of the Python bindings of the load and of one simulation, and of one simulation of every path relative to sbmlsim-core (Rust)](images/benchmarks/native-means.svg)](images/benchmarks/native-means.svg)

<!-- the native paths and the Python bindings, written by `report --native-page` -->

<div class="benchmark-tables" markdown>

What the tables say, for the run of the tables above (the same machine, CPUs and day):

- **One simulation.** The Python layer adds 0.369 ms to sbmlsim-core, 0.857 ms to roadrunner, 1.41 ms to AMICI and 0.57 ms to OpenCOR per simulation (the median over the models of `Python − native`). On the smallest model, `demo`, sbmlsim-core simulates in 0.00369 ms in Rust and 0.233 ms through sbmlsim, 63.1 times; on the largest, `perfusion`, Python ÷ native is 1.17 for sbmlsim-core, 1.05 for roadrunner, 0.976 for AMICI and 0.941 for OpenCOR. The geometric mean of the overhead over the models is 2.97 for sbmlsim-core, 1.75 for roadrunner, 1.38 for AMICI and 2.96 for OpenCOR.
- **The raw speed.** Native against native, relative to the Rust of sbmlsim-core on the same model: roadrunner's C++ takes 1.23 to 39.9 times its time, AMICI's C++ takes 3.78 to 494 times its time and OpenCOR's C++ takes 0.947 to 32.4 times its time (less on `repressilator`). Even through its bindings sbmlsim-core is faster than roadrunner's C++ on `midazolam`, `hctz` and `perfusion`.
- **Loading a model.** The load is each package's own model set-up and not one operation of the engines: Python ÷ native of the load is 3.23 to 7.65 for sbmlsim-core, 1.78 to 5.94 for roadrunner, 1,950 to 22,700 for AMICI and 0.929 to 1.2 for OpenCOR. sbmlsim-core through sbmlsim reads the SBML of the model and sets it up around the module the engine keeps compiled and instantiated, against the instantiation of the module on the Rust path. roadrunner reads the symbols and the units of the model in sbmlsim-compare beside the load from the cache of its JIT. AMICI imports the extension of the model and reads and transforms its SBML to find it in the cache, where the C++ path has the model linked in and only creates it. OpenCOR loads the same CellML into libOpenCOR on both paths.

### The overhead of the Python bindings

#### Simulate: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.724 | 0.977 | 1.35 | 0.253 |
| repressilator | roadrunner | C++ | 0.891 | 1.35 | 1.51 | 0.457 |
| repressilator | AMICI | C++ | 2.74 | 4.02 | 1.47 | 1.29 |
| repressilator | OpenCOR | C++ | 0.686 | 1.17 | 1.71 | 0.485 |
| demo | sbmlsim-core | Rust | 0.00369 | 0.233 | 63.1 | 0.229 |
| demo | roadrunner | C++ | 0.147 | 0.63 | 4.29 | 0.483 |
| demo | AMICI | C++ | 1.82 | 3.22 | 1.77 | 1.41 |
| demo | OpenCOR | C++ | 0.0265 | 0.597 | 22.5 | 0.57 |
| midazolam | sbmlsim-core | Rust | 0.682 | 1.19 | 1.74 | 0.505 |
| midazolam | roadrunner | C++ | 1.43 | 2.42 | 1.69 | 0.984 |
| midazolam | AMICI | C++ | 9.82 | 13.9 | 1.42 | 4.1 |
| midazolam | OpenCOR | C++ | 1.28 | 3.57 | 2.79 | 2.29 |
| hctz | sbmlsim-core | Rust | 1.11 | 1.48 | 1.33 | 0.369 |
| hctz | roadrunner | C++ | 2.07 | 2.92 | 1.42 | 0.857 |
| hctz | AMICI | C++ | 10.5 | 14.6 | 1.39 | 4.12 |
| hctz | OpenCOR | C++ | 1.57 | 3.52 | 2.24 | 1.95 |
| perfusion | sbmlsim-core | Rust | 86.2 | 101 | 1.17 | 15 |
| perfusion | roadrunner | C++ | 120 | 126 | 1.05 | 5.94 |
| perfusion | AMICI | C++ | 1.03e+03 | 1e+03 | 0.976 | -24.9 |
| perfusion | OpenCOR | C++ | 2.79e+03 | 2.63e+03 | 0.941 | -165 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 2.97 | 0.369 |
| **over 5 models** | roadrunner | C++ |  |  | 1.75 | 0.857 |
| **over 5 models** | AMICI | C++ |  |  | 1.38 | 1.41 |
| **over 5 models** | OpenCOR | C++ |  |  | 2.96 | 0.57 |

#### Load: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.161 | 0.545 | 3.38 | 0.384 |
| repressilator | roadrunner | C++ | 4.25 | 21.3 | 5 | 17 |
| repressilator | AMICI | C++ | 0.00914 | 26.5 | 2.89e+03 | 26.4 |
| repressilator | OpenCOR | C++ | 14.1 | 13.1 | 0.929 | -1 |
| demo | sbmlsim-core | Rust | 0.157 | 1.2 | 7.65 | 1.05 |
| demo | roadrunner | C++ | 3.64 | 21.6 | 5.94 | 18 |
| demo | AMICI | C++ | 0.0058 | 26.9 | 4.63e+03 | 26.9 |
| demo | OpenCOR | C++ | 11.7 | 14 | 1.2 | 2.34 |
| midazolam | sbmlsim-core | Rust | 0.426 | 1.37 | 3.23 | 0.949 |
| midazolam | roadrunner | C++ | 10.4 | 18.6 | 1.78 | 8.14 |
| midazolam | AMICI | C++ | 0.0198 | 38.5 | 1.95e+03 | 38.4 |
| midazolam | OpenCOR | C++ | 71.4 | 83.5 | 1.17 | 12.2 |
| hctz | sbmlsim-core | Rust | 0.388 | 1.78 | 4.6 | 1.39 |
| hctz | roadrunner | C++ | 19.1 | 54.9 | 2.88 | 35.8 |
| hctz | AMICI | C++ | 0.0199 | 57.3 | 2.87e+03 | 57.3 |
| hctz | OpenCOR | C++ | 52 | 60.6 | 1.17 | 8.65 |
| perfusion | sbmlsim-core | Rust | 4.89 | 24.2 | 4.94 | 19.3 |
| perfusion | roadrunner | C++ | 486 | 1.43e+03 | 2.95 | 948 |
| perfusion | AMICI | C++ | 0.0585 | 1.33e+03 | 2.27e+04 | 1.33e+03 |
| perfusion | OpenCOR | C++ | 2.27e+03 | 2.47e+03 | 1.09 | 204 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 4.53 | 1.05 |
| **over 5 models** | roadrunner | C++ |  |  | 3.39 | 18 |
| **over 5 models** | AMICI | C++ |  |  | 4.43e+03 | 38.4 |
| **over 5 models** | OpenCOR | C++ |  |  | 1.11 | 8.65 |

### Relative to sbmlsim-core native

| model | engine | path | simulate | load |
|---|---|---|---:|---:|
| repressilator | sbmlsim-core | Rust | 1 | 1 |
| repressilator | sbmlsim-core | Python | 1.35 | 3.38 |
| repressilator | roadrunner | C++ | 1.23 | 26.4 |
| repressilator | roadrunner | Python | 1.86 | 132 |
| repressilator | AMICI | C++ | 3.78 | 0.0567 |
| repressilator | AMICI | Python | 5.55 | 164 |
| repressilator | OpenCOR | C++ | 0.947 | 87.3 |
| repressilator | OpenCOR | Python | 1.62 | 81.1 |
| demo | sbmlsim-core | Rust | 1 | 1 |
| demo | sbmlsim-core | Python | 63.1 | 7.65 |
| demo | roadrunner | C++ | 39.9 | 23.1 |
| demo | roadrunner | Python | 171 | 137 |
| demo | AMICI | C++ | 494 | 0.0368 |
| demo | AMICI | Python | 875 | 171 |
| demo | OpenCOR | C++ | 7.18 | 74.2 |
| demo | OpenCOR | Python | 162 | 89.1 |
| midazolam | sbmlsim-core | Rust | 1 | 1 |
| midazolam | sbmlsim-core | Python | 1.74 | 3.23 |
| midazolam | roadrunner | C++ | 2.1 | 24.5 |
| midazolam | roadrunner | Python | 3.55 | 43.6 |
| midazolam | AMICI | C++ | 14.4 | 0.0464 |
| midazolam | AMICI | Python | 20.4 | 90.3 |
| midazolam | OpenCOR | C++ | 1.88 | 168 |
| midazolam | OpenCOR | Python | 5.24 | 196 |
| hctz | sbmlsim-core | Rust | 1 | 1 |
| hctz | sbmlsim-core | Python | 1.33 | 4.6 |
| hctz | roadrunner | C++ | 1.86 | 49.1 |
| hctz | roadrunner | Python | 2.63 | 142 |
| hctz | AMICI | C++ | 9.43 | 0.0514 |
| hctz | AMICI | Python | 13.1 | 148 |
| hctz | OpenCOR | C++ | 1.41 | 134 |
| hctz | OpenCOR | Python | 3.17 | 156 |
| perfusion | sbmlsim-core | Rust | 1 | 1 |
| perfusion | sbmlsim-core | Python | 1.17 | 4.94 |
| perfusion | roadrunner | C++ | 1.4 | 99.4 |
| perfusion | roadrunner | Python | 1.46 | 293 |
| perfusion | AMICI | C++ | 11.9 | 0.012 |
| perfusion | AMICI | Python | 11.6 | 272 |
| perfusion | OpenCOR | C++ | 32.4 | 464 |
| perfusion | OpenCOR | Python | 30.5 | 506 |
| **geometric mean of 5** | sbmlsim-core | Rust | 1 | 1 |
| **geometric mean of 5** | sbmlsim-core | Python | 2.97 | 4.53 |
| **geometric mean of 5** | roadrunner | C++ | 3.06 | 37.4 |
| **geometric mean of 5** | roadrunner | Python | 5.34 | 127 |
| **geometric mean of 5** | AMICI | C++ | 19.8 | 0.0359 |
| **geometric mean of 5** | AMICI | Python | 27.3 | 159 |
| **geometric mean of 5** | OpenCOR | C++ | 3.58 | 147 |
| **geometric mean of 5** | OpenCOR | Python | 10.6 | 162 |

- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI and the C++ library of libOpenCOR. COPASI has no native path, see [Native benchmarks](native.md#copasi).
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

`results/` is ignored by the repository, so the files do not turn up as changes of a checkout. The method is the one of a microbenchmark: the simulations of a cell are timed `--repetitions` times after three untimed ones (`WARMUPS` of the module), that is one round whose median is its time, and the cell is the median of `--rounds` such rounds; the engines of a model take turns within a round, so the machine treats them alike, and a model is measured on its own with the points and rounds it carries. A scan is seconds rather than milliseconds, so it runs once before the timed runs and then once per round. The agreement is measured in simulations of its own at atol 1e-12 and rtol 1e-10, where the engines agree, see [The engines](engines.md), while every speed of the table is measured at the defaults of `Simulator`, i.e. at the tolerances of a run. Pin the process to a fixed set of cores, as the runs of this page did, if you want numbers which compare across runs, and read the ratios rather than the seconds if you want to compare with the tables above: the medians survive a machine which is busy now and then, and the ratios survive a machine which is slower than this one throughout.
