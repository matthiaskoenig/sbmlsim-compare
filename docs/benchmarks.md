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
| repressilator | 101 | 1000 | 20 | 3 | 5 |
| demo | 101 | 1000 | 20 | 3 | 5 |
| midazolam | 101 | 1000 | 20 | 3 | 5 |
| hctz | 101 | 1000 | 20 | 3 | 5 |
| perfusion | 101 | 8 | 3 | 1 | 3 |

### Loading a model

| model | engine | load s | first compile s | compile s | convert s | instantiate s |
|---|---|---:|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 0.000752 | 0.00803 | 0.000891 |  | 0.000283 |
| repressilator | roadrunner | 0.0199 | 0.0516 |  |  |  |
| repressilator | COPASI | 0.0558 | 0.0706 |  |  |  |
| repressilator | AMICI | 0.0256 | 0.0266 |  |  |  |
| repressilator | OpenCOR | 0.0305 | 0.0531 |  | 0.000599 | 0.0129 |
| demo | sbmlsim-core | 0.0016 | 0.00542 | 0.00151 |  | 0.000278 |
| demo | roadrunner | 0.0195 | 0.0529 |  |  |  |
| demo | COPASI | 0.051 | 0.0515 |  |  |  |
| demo | AMICI | 0.0244 | 0.0247 |  |  |  |
| demo | OpenCOR | 0.0301 | 0.0325 |  | 0.000517 | 0.0124 |
| midazolam | sbmlsim-core | 0.00193 | 0.0222 | 0.00729 |  | 0.000911 |
| midazolam | roadrunner | 0.0193 | 0.219 |  |  |  |
| midazolam | COPASI | 0.162 | 0.151 |  |  |  |
| midazolam | AMICI | 0.0357 | 0.0348 |  |  |  |
| midazolam | OpenCOR | 0.0889 | 0.085 |  | 0.00248 | 0.0785 |
| hctz | sbmlsim-core | 0.00258 | 0.0136 | 0.00696 |  | 0.000803 |
| hctz | roadrunner | 0.053 | 0.213 |  |  |  |
| hctz | COPASI | 0.184 | 0.177 |  |  |  |
| hctz | AMICI | 0.0573 | 0.0553 |  |  |  |
| hctz | OpenCOR | 0.0721 | 0.0698 |  | 0.00312 | 0.0589 |
| perfusion | sbmlsim-core | 0.0262 | 0.277 | 0.323 |  | 0.012 |
| perfusion | roadrunner | 1.44 | 4.23 |  |  |  |
| perfusion | COPASI | 8.06 | 5.83 |  |  |  |
| perfusion | AMICI | 1.25 | 1.19 |  |  |  |
| perfusion | OpenCOR | 2.68 | 2.4 |  | 0.0509 | 2.59 |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 1.05 | 0.91 | 0.159 |
| repressilator | roadrunner | 1.35 | 1.24 | 0.197 |
| repressilator | COPASI | 2.23 | 2.69 | 0.398 |
| repressilator | AMICI | 4.07 | 4.03 | 0.551 |
| repressilator | OpenCOR | 1.18 | 1.17 | 0.182 |
| demo | sbmlsim-core | 0.291 | 0.0704 | 0.046 |
| demo | roadrunner | 0.606 | 0.363 | 0.0691 |
| demo | COPASI | 1.56 | 1.94 | 0.291 |
| demo | AMICI | 3.08 | 2.87 | 0.405 |
| demo | OpenCOR | 0.606 | 0.474 | 0.086 |
| midazolam | sbmlsim-core | 1.18 | 1.2 | 0.369 |
| midazolam | roadrunner | 2.26 | 2.03 | 0.345 |
| midazolam | COPASI | 19.2 | 19 | 2.75 |
| midazolam | AMICI | 14.3 | 13.7 | 2.41 |
| midazolam | OpenCOR | 3.18 | 2.98 | 0.492 |
| hctz | sbmlsim-core | 1.58 | 1.48 | 0.39 |
| hctz | roadrunner | 2.7 | 2.36 | 0.362 |
| hctz | COPASI | 17.5 | 17.2 | 2.51 |
| hctz | AMICI | 14.2 | 13.5 | 2.3 |
| hctz | OpenCOR | 3.15 | 2.77 | 0.422 |
| perfusion | sbmlsim-core | 95 | 0.773 | 0.2 |
| perfusion | roadrunner | 130 | 0.985 | 0.224 |
| perfusion | COPASI | 6.42e+04 | 411 | 73.4 |
| perfusion | AMICI | 2.14e+03 | 15.2 | 2.95 |
| perfusion | OpenCOR | 2.46e+03 | 20.7 | 4.32 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 26.5 | 1.29 | 1.37 | 1.23 |
| repressilator | COPASI | 74.2 | 2.13 | 2.96 | 2.49 |
| repressilator | AMICI | 34.1 | 3.89 | 4.43 | 3.45 |
| repressilator | OpenCOR | 40.6 | 1.13 | 1.29 | 1.14 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 12.2 | 2.08 | 5.15 | 1.5 |
| demo | COPASI | 31.9 | 5.38 | 27.5 | 6.32 |
| demo | AMICI | 15.3 | 10.6 | 40.8 | 8.8 |
| demo | OpenCOR | 18.8 | 2.08 | 6.74 | 1.87 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 10 | 1.92 | 1.69 | 0.937 |
| midazolam | COPASI | 83.7 | 16.3 | 15.9 | 7.46 |
| midazolam | AMICI | 18.5 | 12.2 | 11.5 | 6.55 |
| midazolam | OpenCOR | 46 | 2.7 | 2.49 | 1.33 |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 20.5 | 1.71 | 1.6 | 0.928 |
| hctz | COPASI | 71.3 | 11.1 | 11.6 | 6.43 |
| hctz | AMICI | 22.2 | 9.04 | 9.15 | 5.9 |
| hctz | OpenCOR | 27.9 | 2 | 1.87 | 1.08 |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner | 55.1 | 1.37 | 1.28 | 1.12 |
| perfusion | COPASI | 307 | 677 | 532 | 368 |
| perfusion | AMICI | 47.7 | 22.6 | 19.7 | 14.8 |
| perfusion | OpenCOR | 102 | 25.9 | 26.8 | 21.6 |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 20.5 | 1.64 | 1.89 | 1.13 |
| **geometric mean of 5** | COPASI | 84.6 | 17 | 24 | 12.3 |
| **geometric mean of 5** | AMICI | 25.2 | 10 | 13 | 7.05 |
| **geometric mean of 5** | OpenCOR | 39.8 | 3.19 | 4.05 | 2.32 |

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
| hctz | OpenCOR | 5.45e-11 | 0 |
| perfusion | sbmlsim-core | 0 | 0 |
| perfusion | roadrunner | 7.49e-06 | 0 |
| perfusion | COPASI | 7.81e-03 | 0 |
| perfusion | AMICI | 6.23e-06 | 0 |
| perfusion | OpenCOR | 2.89e-06 | 0 |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0 (git ed583ef7 with changes), sbmlsim 0.69.5 (git cad83f72), sbmlsim-core 0.69.1, libroadrunner 2.12.0.dev780, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261202.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 5 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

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

The tables and the figures of this page are run 47430649256 of the workflow `benchmark` measured on 2026-12-04 21:43 to 22:56 UTC, the run the [dashboard](dashboard/?run=benchmark) lists as measured at the same times, pinned to the CPUs 120-127 after its wait for a quiet machine: the load average of the last minute was 1.61 when the measurement started (`docs/data/conditions.json`) and 0.87 to 5.37 during its measurements (the load every measurement records, `environment.machine.load`). It measured sbmlsim 0.69.5 (git cad83f72), sbmlsim-core 0.69.1, libroadrunner 2.12.0.dev780, python-copasi 4.49.312, amici 1.2.0, libopencor 2.20261202.0 and sbml2cellml 0.6.2 (`docs/data/engines.json`).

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

- **One simulation.** The Python layer adds 0.409 ms to sbmlsim-core, 0.654 ms to roadrunner, 1.37 ms to AMICI and 1.39 ms to OpenCOR per simulation (the median over the models of `Python − native`). On the smallest model, `demo`, sbmlsim-core simulates in 0.0255 ms in Rust and 0.236 ms through sbmlsim, 9.25 times; on the largest, `perfusion`, Python ÷ native is 1.06 for sbmlsim-core, 1.03 for roadrunner, 0.958 for AMICI and 1 for OpenCOR. The geometric mean of the overhead over the models is 2.01 for sbmlsim-core, 1.63 for roadrunner, 1.32 for AMICI and 2.85 for OpenCOR.
- **The raw speed.** Native against native, relative to the Rust of sbmlsim-core on the same model: roadrunner's C++ takes 1.27 to 5.78 times its time, AMICI's C++ takes 3.69 to 63.1 times its time and OpenCOR's C++ takes 0.85 to 29.1 times its time (less on `repressilator` and `demo`). Even through its bindings sbmlsim-core is faster than roadrunner's C++ on `midazolam`, `hctz` and `perfusion`.
- **Loading a model.** The load is each package's own model set-up and not one operation of the engines: Python ÷ native of the load is 2.82 to 6.81 for sbmlsim-core, 1.57 to 5.22 for roadrunner, 1,960 to 20,100 for AMICI and 1 to 1.06 for OpenCOR. sbmlsim-core through sbmlsim reads the SBML of the model and sets it up around the module the engine keeps compiled and instantiated, against the instantiation of the module on the Rust path. roadrunner reads the symbols and the units of the model in sbmlsim-compare beside the load from the cache of its JIT. AMICI imports the extension of the model and reads and transforms its SBML to find it in the cache, where the C++ path has the model linked in and only creates it. OpenCOR loads the same CellML into libOpenCOR on both paths.

### The overhead of the Python bindings

#### Simulate: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.693 | 0.997 | 1.44 | 0.304 |
| repressilator | roadrunner | C++ | 0.882 | 1.33 | 1.51 | 0.447 |
| repressilator | AMICI | C++ | 2.56 | 3.92 | 1.53 | 1.37 |
| repressilator | OpenCOR | C++ | 0.589 | 1.15 | 1.95 | 0.556 |
| demo | sbmlsim-core | Rust | 0.0255 | 0.236 | 9.25 | 0.21 |
| demo | roadrunner | C++ | 0.147 | 0.555 | 3.77 | 0.408 |
| demo | AMICI | C++ | 1.61 | 2.85 | 1.77 | 1.25 |
| demo | OpenCOR | C++ | 0.0246 | 0.543 | 22.1 | 0.518 |
| midazolam | sbmlsim-core | Rust | 0.624 | 1.04 | 1.67 | 0.419 |
| midazolam | roadrunner | C++ | 1.43 | 2.1 | 1.47 | 0.669 |
| midazolam | AMICI | C++ | 9.88 | 12.3 | 1.24 | 2.41 |
| midazolam | OpenCOR | C++ | 1.28 | 2.92 | 2.29 | 1.65 |
| hctz | sbmlsim-core | Rust | 1.07 | 1.48 | 1.38 | 0.409 |
| hctz | roadrunner | C++ | 1.92 | 2.57 | 1.34 | 0.654 |
| hctz | AMICI | C++ | 10.5 | 12.8 | 1.22 | 2.32 |
| hctz | OpenCOR | C++ | 1.52 | 2.9 | 1.91 | 1.39 |
| perfusion | sbmlsim-core | Rust | 83.6 | 88.6 | 1.06 | 4.99 |
| perfusion | roadrunner | C++ | 121 | 125 | 1.03 | 4.01 |
| perfusion | AMICI | C++ | 929 | 890 | 0.958 | -38.8 |
| perfusion | OpenCOR | C++ | 2.43e+03 | 2.43e+03 | 1 | 4.98 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 2.01 | 0.409 |
| **over 5 models** | roadrunner | C++ |  |  | 1.63 | 0.654 |
| **over 5 models** | AMICI | C++ |  |  | 1.32 | 1.37 |
| **over 5 models** | OpenCOR | C++ |  |  | 2.85 | 1.39 |

#### Load: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.118 | 0.468 | 3.95 | 0.349 |
| repressilator | roadrunner | C++ | 4.24 | 21 | 4.95 | 16.7 |
| repressilator | AMICI | C++ | 0.00815 | 25.6 | 3.14e+03 | 25.6 |
| repressilator | OpenCOR | C++ | 12.3 | 13 | 1.06 | 0.675 |
| demo | sbmlsim-core | Rust | 0.155 | 1.06 | 6.81 | 0.902 |
| demo | roadrunner | C++ | 3.64 | 19 | 5.22 | 15.4 |
| demo | AMICI | C++ | 0.00602 | 23.6 | 3.91e+03 | 23.6 |
| demo | OpenCOR | C++ | 11.7 | 12.2 | 1.04 | 0.474 |
| midazolam | sbmlsim-core | Rust | 0.418 | 1.18 | 2.82 | 0.761 |
| midazolam | roadrunner | C++ | 10.4 | 16.4 | 1.57 | 5.97 |
| midazolam | AMICI | C++ | 0.0173 | 33.9 | 1.96e+03 | 33.9 |
| midazolam | OpenCOR | C++ | 71.1 | 73.7 | 1.04 | 2.62 |
| hctz | sbmlsim-core | Rust | 0.379 | 1.54 | 4.06 | 1.16 |
| hctz | roadrunner | C++ | 19 | 48.5 | 2.55 | 29.5 |
| hctz | AMICI | C++ | 0.0199 | 53 | 2.66e+03 | 53 |
| hctz | OpenCOR | C++ | 51.7 | 53.3 | 1.03 | 1.62 |
| perfusion | sbmlsim-core | Rust | 4.62 | 21.3 | 4.6 | 16.7 |
| perfusion | roadrunner | C++ | 478 | 1.38e+03 | 2.88 | 902 |
| perfusion | AMICI | C++ | 0.0596 | 1.2e+03 | 2.01e+04 | 1.2e+03 |
| perfusion | OpenCOR | C++ | 2.19e+03 | 2.2e+03 | 1 | 10.4 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 4.27 | 0.902 |
| **over 5 models** | roadrunner | C++ |  |  | 3.13 | 16.7 |
| **over 5 models** | AMICI | C++ |  |  | 4.19e+03 | 33.9 |
| **over 5 models** | OpenCOR | C++ |  |  | 1.03 | 1.62 |

### Relative to sbmlsim-core native

| model | engine | path | simulate | load |
|---|---|---|---:|---:|
| repressilator | sbmlsim-core | Rust | 1 | 1 |
| repressilator | sbmlsim-core | Python | 1.44 | 3.95 |
| repressilator | roadrunner | C++ | 1.27 | 35.8 |
| repressilator | roadrunner | Python | 1.92 | 177 |
| repressilator | AMICI | C++ | 3.69 | 0.0689 |
| repressilator | AMICI | Python | 5.66 | 216 |
| repressilator | OpenCOR | C++ | 0.85 | 104 |
| repressilator | OpenCOR | Python | 1.65 | 109 |
| demo | sbmlsim-core | Rust | 1 | 1 |
| demo | sbmlsim-core | Python | 9.25 | 6.81 |
| demo | roadrunner | C++ | 5.78 | 23.4 |
| demo | roadrunner | Python | 21.8 | 122 |
| demo | AMICI | C++ | 63.1 | 0.0388 |
| demo | AMICI | Python | 112 | 152 |
| demo | OpenCOR | C++ | 0.965 | 75.7 |
| demo | OpenCOR | Python | 21.3 | 78.8 |
| midazolam | sbmlsim-core | Rust | 1 | 1 |
| midazolam | sbmlsim-core | Python | 1.67 | 2.82 |
| midazolam | roadrunner | C++ | 2.29 | 24.9 |
| midazolam | roadrunner | Python | 3.36 | 39.2 |
| midazolam | AMICI | C++ | 15.8 | 0.0413 |
| midazolam | AMICI | Python | 19.7 | 81.1 |
| midazolam | OpenCOR | C++ | 2.04 | 170 |
| midazolam | OpenCOR | Python | 4.69 | 176 |
| hctz | sbmlsim-core | Rust | 1 | 1 |
| hctz | sbmlsim-core | Python | 1.38 | 4.06 |
| hctz | roadrunner | C++ | 1.8 | 50.1 |
| hctz | roadrunner | Python | 2.41 | 128 |
| hctz | AMICI | C++ | 9.8 | 0.0526 |
| hctz | AMICI | Python | 12 | 140 |
| hctz | OpenCOR | C++ | 1.42 | 136 |
| hctz | OpenCOR | Python | 2.72 | 141 |
| perfusion | sbmlsim-core | Rust | 1 | 1 |
| perfusion | sbmlsim-core | Python | 1.06 | 4.6 |
| perfusion | roadrunner | C++ | 1.44 | 103 |
| perfusion | roadrunner | Python | 1.49 | 299 |
| perfusion | AMICI | C++ | 11.1 | 0.0129 |
| perfusion | AMICI | Python | 10.6 | 260 |
| perfusion | OpenCOR | C++ | 29.1 | 474 |
| perfusion | OpenCOR | Python | 29.1 | 477 |
| **geometric mean of 5** | sbmlsim-core | Rust | 1 | 1 |
| **geometric mean of 5** | sbmlsim-core | Python | 2.01 | 4.27 |
| **geometric mean of 5** | roadrunner | C++ | 2.13 | 40.5 |
| **geometric mean of 5** | roadrunner | Python | 3.47 | 127 |
| **geometric mean of 5** | AMICI | C++ | 13.2 | 0.0376 |
| **geometric mean of 5** | AMICI | Python | 17.4 | 157 |
| **geometric mean of 5** | OpenCOR | C++ | 2.33 | 154 |
| **geometric mean of 5** | OpenCOR | Python | 6.66 | 159 |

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
