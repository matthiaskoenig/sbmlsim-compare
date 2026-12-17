# Benchmarks

The benchmark measures five engines: [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), the native Rust engine used by sbmlsim, which compiles SBML model equations to native code through C, and roadrunner, COPASI, AMICI and OpenCOR, which run through the simulator of sbmlsim-compare on the same plans, see [The engines](engines.md). This page is what each of them costs and how closely each agrees with sbmlsim-core. `sbmlsim_compare.benchmark` loads, simulates and scans four packaged models of sbmlsim and one large model in every engine which is installed, compares the results with sbmlsim-core and writes the [measurement JSON](measurement.md) of the run (corpus `benchmark`), from which the tables and the figures of this page are written.

Read a cell together with its configuration. Every number belongs to one machine, one model, one number of output times, one number of points and one number of workers, and the engines change places when any of those change: the two sections after the tables measure the same scan again, cold against warm and over the width of the output grid, and the same two engines run between 6.8 times apart and 1.4 times apart across them. The tables answer "what does this cost here", they do not rank the engines.

## How fair is this benchmark?

**It is run as fairly as we can, and it is not neutral.** sbmlsim-core is our own simulator, these measurements are how we find what to improve in it, and we improve it against them: it is the engine this benchmark is optimised for, and the other engines are not. Read every number with that in mind, and treat this page as a measurement of our own work rather than as a ranking of the field.

What we do to keep it honest:

- **One simulation for every engine.** Each engine is given the same plan, compiled once by sbmlsim: the same start and end, the same output times, the same changes at the same times and the same steady states, see [The engines](engines.md). None of them is asked for less work than another.
- **The same tolerances.** Every engine is set to the same relative and absolute tolerance, and where an engine has one tolerance per state and another has a single one, the single one is the tighter of the two, so it never integrates more loosely than its neighbour (`COPASI_ATOL_FACTOR` of the executor of COPASI).
- **Each engine as its own documentation drives it.** Every engine is loaded and run through the calls its own documentation and examples use, which [The engines](engines.md) shows in full for each one, and not through a path of our invention.
- **The numbers are checked before they are compared.** A time only enters a comparison when the result of that engine agrees with sbmlsim-core on the model within the criterion; an engine which computed something else is reported and not ranked.
- **Everything is published.** The raw [measurement JSON](measurement.md) of every run, the versions of every engine, the machine and its load are on the [dashboard](dashboard/), so any number here can be taken apart.

What we cannot promise:

- **A faster setting may exist for another tool.** Each simulator has settings we do not use - another integrator, another linear solver, another tolerance per state, a compiled model cached differently, a bulk interface we do not call. We measure the straightforward way of running each one, not the fastest way its authors could run it.
- **We tune ours and not theirs.** When a measurement here shows sbmlsim-core slow on something, we go and fix sbmlsim-core. Nobody does that for the other engines on this page, so the gap between "what the tool does here" and "what the tool could do" is smaller for ours than for theirs.
- **One machine, one moment.** Every number belongs to one CPU, one build of one version and one load of the machine, which the section on [the run](#the-run) and the cell configurations say in detail.

If an engine is driven in a way its authors would not recommend, or a setting would be a fairer default, please [open an issue](https://github.com/matthiaskoenig/sbmlsim-compare/issues): a correction of this kind is the most useful contribution this project can get.

## How the simulations were run

Every number on this page and in the [dashboard](dashboard/) comes from the same recipe. The dashboard repeats it under **How this was measured** of each view, read from the run itself, so a published measurement always says what it was measured with.

**The simulation.** One timecourse per model, the same for every engine: the plan sbmlsim compiles from its `Simulation` (start, end, the changes at their times, the steady states), handed to each engine through the calls of [How each engine is run](engines.md#how-each-engine-is-run). The benchmark asks for **101 equidistant output times**; the [sweep](#the-sweep-over-the-output-times) asks for 8 to 8192 of them, doubling, and measures the timed simulation alone.

**The tolerances.** Every engine integrates at the same accuracy.

| | relative | absolute |
|---|---:|---:|
| the timed simulation | `1e-10` | `1e-10` of every state |
| the simulation compared with sbmlsim-core | `1e-10` | `1e-12` |

The absolute tolerance is per state where an engine has one per state (sbmlsim-core, roadrunner, AMICI, OpenCOR). COPASI has a single absolute tolerance for the whole system, and gets the smallest of the per-state ones times `COPASI_ATOL_FACTOR` (`1e-2`), so it never integrates more loosely than its neighbour. The integrator of each engine is its own default for a stiff system: CVODE in sbmlsim-core, roadrunner and AMICI, LSODA in COPASI, CVODE in libOpenCOR.

The speed is measured at the first row and the agreement at the second: a time is only compared once that engine's result, integrated again at the tighter tolerances, agrees with sbmlsim-core on the model, see [Agreement](agreement/). An engine is never timed at one accuracy and checked at another looser one.

**What a cell is.** A measurement is not one call of a clock.

| | |
|---|---|
| warm-ups | 3 simulations before the timed ones, not measured |
| a round | the median of 20 timed simulations |
| a cell | the median of 5 rounds, never fewer than 3 |

A large model is measured in fewer and shorter rounds, since one of its simulations is seconds in some engines; the run records the number for every model and the dashboard shows the range. Scans are measured over **1000 points** for a small model and fewer for a large one.

**The two model backends of sbmlsim-core.** sbmlsim-core runs a model on its native C model (`native-c`), the C of the model compiled by the C compiler of the machine into a cached library, or on its JIT (`native-jit`, the default of sbmlsim), which compiles the same functions in the process with Cranelift. Both are measured, as the rows `sbmlsim-core` and `sbmlsim-core (JIT)` of the engine benchmark and the paths `python-jit` and `rust-jit` of the [native benchmark](native.md#the-paths). The JIT gives the bits and the solver counters of the C model, so the two differ only in the time to compile a model and in the speed of the code: `compile` of the JIT is milliseconds where the C compiler takes a tenth of a second to a minute, and a model the JIT does not compile (one with a `delay`) is no measurement of the JIT. The other rows of sbmlsim-core are the native C model.

**What is measured apart.** `load`, `compile` and the scans are phases of their own, so the simulation is the integration and not the compilation of the model, see [What an engine runs](engines.md#what-an-engine-runs). OpenCOR's conversion of the SBML to CellML (`convert`) and the instantiation which compiles the code of its model (`instantiate`) are measured as their own phases for the same reason.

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
# the npm release of sbmlsim-core in headless Chromium and in Node, after their own wait
uv run --no-sync python -m sbmlsim_compare.machine wait --cpus 120-127 --max-load 32 --out results/conditions-native-wasm.json
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native wasm results/tasks --out results/native --runtime chromium
taskset -c 120-127 uv run --no-sync python -m sbmlsim_compare native wasm results/tasks --out results/native --runtime node
uv run --no-sync python -m sbmlsim_compare native check results/native --tasks results/tasks --engines core roadrunner amici opencor \
    --paths python rust cpp wasm-chromium wasm-node
# 5. the measurements into docs/data, and the tables and figures of this page from them
#    (`report --benchmark-page --figure`, `report --native-page --native-figure`, `report --wasm-page`
#    and the stack)
uv run --no-sync python scripts/benchmark/page.py results
```

`scripts/benchmark/run.sh results` is steps 1 to 4 (the native tasks written before the wait, the harnesses of AMICI built before they are timed), with the settings of its header (`BENCHMARK_ENGINES`, `BENCHMARK_CPUS`, `BENCHMARK_MAX_LOAD`, `BENCHMARK_TIMEOUT`, `SBMLSIM_BRANCH`); a run whose machine does not become quiet within six hours, all its waits together, measures nothing more and fails with the exit code 75. With `BENCHMARK_ENGINES=develop` (`engines: develop` of the workflow, by hand) steps 1 and 2 build the heads of the development branches of the engines instead of taking their releases, see [The releases and the development heads](#the-releases-and-the-development-heads). Every measurement records the exact versions it ran with (`environment.packages` and `environment.sources`, the commit of a package installed from a repository, the tag and commit of the crates of the Rust path, the commit of libroadrunner of the C++ path), the CPUs it was pinned to and the load of the machine (`environment.machine.affinity` and `load`); `results/uv.lock` and `results/Cargo.lock` are the whole environment. Step 5 is the update of this page from a run (or from the artifact `measurements-benchmark` of a run of the workflow), the measurements committed to [`docs/data/benchmarks`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/benchmarks) and [`docs/data/native`](https://github.com/matthiaskoenig/sbmlsim-compare/tree/develop/docs/data/native) by a pull request, so the page is always the tables and figures of committed data.

**Starting a run.** Nothing runs on a schedule: the suites are run locally from time to time. On `hu-gpu` run `scripts/benchmark/run.sh results` (steps 1 to 4 above). To start the workflow by hand: `gh-axi workflow run benchmark.yml --ref develop --field engines=release` (or `engines=develop` for the heads of the development branches).

**The machine.** `hu-gpu`: two AMD EPYC 7763 (64 cores and 128 hardware threads each, 256 in all, two NUMA nodes) with 2 TB of memory, Ubuntu 24.04, the frequency governor `schedutil`. It is shared with other work and has no CPU reserved for the benchmark, which needs root: the run pins itself to one hardware thread of each of eight cores of the second socket (`120-127`) and waits until those CPUs and their siblings (`248-255`) are idle (at most 5 % busy over 30 seconds) and the load of the machine is at most 32, an eighth of the hardware threads: the CPUs it keeps busy, on average over the same 30 seconds, the load average without the tasks which wait uninterruptibly (on a file system, say), which take no CPU. The node hpc-cms01-018 of hu-hpc held a load average of 136 for six hours with every CPU idle, and the rule of the load average kept the run of 2026-12-13 from measuring anything. The load average is still what a measurement records, and the conditions it measured with are written beside the measurements (`conditions.json` before, `after.json` after). The wait runs before every model of the engine benchmark (`--quiet`, `conditions-models.json`) and before the native benchmark (`conditions-native.json`, and `conditions-native-cpp.json` before its native paths, after the harnesses of AMICI are built from the replays of its Python path), not once before the whole run: the first run of the machine, run 47220456019 (measured 2026-12-03 22:48 to 2026-12-04 00:02 UTC), passed its single wait at a load of 0.76, and other work which started during its engine benchmark held the load at 66 to 99 from its third model to the end of its native benchmark, which the load each measurement records (`environment.machine.load`) shows, so no rule checked at the start alone can tell a quiet measurement. The busy share of the pinned CPUs and their siblings is the rule which guards the cores the run measures on, and it cannot be read while the run uses them; the load of the whole machine is the second rule because the run shares more than its cores with the other work, the memory bandwidth, the third level cache of a core complex and the power budget of the socket, which sets the clocks. A model is measured in turns of the engines, so a load which changes within a model reaches every engine of it alike, and the median of the rounds of a cell, below, keeps out a disturbance shorter than a round.

**The runner.** The runner of the machine is registered with the label `hu-gpu-benchmark`, which only the job `measure` of the workflow `benchmark` names, and runs as an unprivileged user from its crontab (`scripts/benchmark/runner/`). The repository is public, so a pull request of a fork could name the label in a workflow of its own; the hook of the runner (`job-started.sh`, `ACTIONS_RUNNER_HOOK_JOB_STARTED`), a file of the machine which no workflow can change, refuses every job but one of `benchmark.yml` of `develop` started by hand (`workflow_dispatch`, so nothing scheduled reaches the machine), before a step of it runs. The job reads the repository only (`contents: read`), and the publication runs on a hosted runner.

The large model is `benchmarks/models/machine_perfusion_liver_flat.xml`, the liver of a normothermic machine perfusion: 839 species, 1007 reactions, 570 parameters, 387 rules and 43 compartments in 2.6 MB, which is twelve times the largest packaged model, scanned over the flow of its pump. It is in the repository and no part of the package, so no install carries it, see `benchmarks/models/README.md`. One of its simulations is tens of seconds in COPASI, so it is scanned over as many points as the parallel scan has workers and uses fewer calls per round than the packaged models, which the first table of the run says of every model.

`--no-sync` keeps the environment as it is. COPASI and OpenCOR come with the extra `dev` and sbmlsim-core with every install, since its bindings are a dependency of sbmlsim in `uv.lock`. AMICI comes from the extra `amici` (`uv sync --extra dev --extra amici`), which is built from source, see [The extras](installation.md#the-extras); an environment without it measures the four other engines. An engine which is not installed is skipped and named below the table, so a shorter table is never a slow engine.

The dedicated five-model runner requests at least eight warm rounds for each Python and native timing, including perfusion. Cold measurements use one call. The other corpus workflows retain their own sampling settings.

What that leaves of a cell: a cell is the median of its rounds, each round the median of its timed calls, and the engines of a model take turns within a round. A median of medians is what makes a measurement on a machine which is not perfectly idle worth reading at all: a round which was slow because something else ran moves a mean and does not move a median, and an earlier version of this page reported means with their deviations, where a disturbed cell announced itself with a deviation of a quarter of its mean and had to be measured again. The ratios against sbmlsim-core are the other half of the same idea. A ratio of two medians measured in the same turns of the same run survives a machine which is uniformly busy, while the seconds do not, so the ratios are the part of this page which carries to another machine. Pinning is what makes either possible: an earlier unpinned measurement had roadrunner ahead of sbmlsim-core on the parallel scan of HCTZ, 0.506 seconds against 0.622, the opposite of every pinned run since.

## The stack

Every row of every table of this page names the libraries and the machine it ran with, read from the measurements of the run and never typed: the CPU with its vector extensions, the CPUs a measurement was pinned to, the memory, the operating system and the kernel, the range of the load average of the last minute over the measurements and before the run (`environment.machine`, `conditions.json`), Python with the packages of the engines, and for every engine and path the build it ran: the version, the model backend, the C compiler and its flags of the native C model of sbmlsim-core, the Rust toolchain of the Rust path (`environment.rust`), and for the WebAssembly paths the npm release of sbmlsim-core, the browser or Node with its version of V8, the features of WebAssembly of the engine and the resolution of the clock (`environment.wasm`), see [WebAssembly benchmarks](webassembly.md). The [dashboard](dashboard/?run=benchmark) shows the same rows under "Stack" of a run.

<!-- the stack of this page, written by `scripts/benchmark/page.py` -->

<div class="benchmark-tables" markdown>

| | |
|---|---|
| CPU | AMD EPYC 7713 64-Core Processor |
| vector extensions | sse4_2 avx avx2 fma |
| hardware threads | 256 |
| pinned to the CPUs | 0-7 |
| idle before the run, with their siblings | 0-7,128-135 |
| frequency governor | performance |
| kernel | Linux 6.12.0-160000.36-default |
| C library | glibc |
| runner | local |
| load average of the last minute | 1.43 to 10.1 during the measurements, 5.41 before the run |
| Python | 3.14.10 |
| sbmlsim (PyPI) | 0.71.1 |
| sbmlsim-core (PyPI) | 0.75.0 |
| libroadrunner (PyPI) | 2.12.0 |
| python-copasi (PyPI) | 4.49.313 |
| amici (PyPI) | 1.2.0 |
| libopencor (PyPI) | 2.20261205.0 |
| sbml2cellml (PyPI) | 0.6.2 |
| python-libsbml (PyPI) | 5.22.0 |
| numpy (PyPI) | 2.5.5 |
| scipy (PyPI) | 1.18.1 |
| sbmlsim-core, Python | 0.75.0; model backend native-c; C compiler cc: cc (SUSE Linux) 15.3.0, flags -O3 -march=native -ffp-contract=off -fno-fast-math -fPIC -shared |
| sbmlsim-core, Rust | 0.75.0 (git 024c18da); model backend native-c; C compiler cc: cc (SUSE Linux) 15.3.0, flags -O3 -march=native -ffp-contract=off -fno-fast-math -fPIC -shared; sbmlsim-core commit 024c18da |
| roadrunner, Python | 2.12.0; jit_optimization O2 |
| roadrunner, C++ | 2.12.0 (git daa01183); jit_optimization O2 |
| COPASI, Python | 4.49.313 |
| COPASI, C++ | 4.49.313 |
| AMICI, Python | 1.2.0 |
| AMICI, C++ | 1.2.0 |
| OpenCOR, Python | 2.20261205.0 |
| OpenCOR, C++ | 2.20261205.0 |

</div>

<!-- the end of the stack of this page -->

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
| repressilator | sbmlsim-core | 0.00088 | 0.0268 | 0.113 |  | 8.9e-06 |
| repressilator | roadrunner | 0.0195 | 0.0563 |  |  |  |
| repressilator | COPASI | 0.0542 | 0.136 |  |  |  |
| repressilator | AMICI | 0.025 | 0.0306 |  |  |  |
| repressilator | OpenCOR | 0.0281 | 0.266 |  | 0.000557 | 0.0123 |
| demo | sbmlsim-core | 0.00183 | 0.00781 | 0.11 |  | 7.83e-06 |
| demo | roadrunner | 0.0192 | 0.0521 |  |  |  |
| demo | COPASI | 0.0494 | 0.0488 |  |  |  |
| demo | AMICI | 0.0241 | 0.0248 |  |  |  |
| demo | OpenCOR | 0.0277 | 0.034 |  | 0.00049 | 0.0119 |
| midazolam | sbmlsim-core | 0.00228 | 0.015 | 0.617 |  | 8.07e-05 |
| midazolam | roadrunner | 0.0189 | 0.205 |  |  |  |
| midazolam | COPASI | 0.156 | 0.148 |  |  |  |
| midazolam | AMICI | 0.0354 | 0.0342 |  |  |  |
| midazolam | OpenCOR | 0.0835 | 0.0798 |  | 0.00233 | 0.0747 |
| hctz | sbmlsim-core | 0.00272 | 0.0341 | 0.407 |  | 5.37e-05 |
| hctz | roadrunner | 0.0516 | 0.199 |  |  |  |
| hctz | COPASI | 0.178 | 0.173 |  |  |  |
| hctz | AMICI | 0.0575 | 0.0557 |  |  |  |
| hctz | OpenCOR | 0.0666 | 0.0761 |  | 0.00286 | 0.0553 |
| perfusion | sbmlsim-core | 0.0261 | 0.344 | 31.6 |  | 0.00114 |
| perfusion | roadrunner | 1.41 | 4.05 |  |  |  |
| perfusion | COPASI | 7.7 | 5.35 |  |  |  |
| perfusion | AMICI | 1.22 | 1.13 |  |  |  |
| perfusion | OpenCOR | 2.64 | 2.32 |  | 0.05 | 2.57 |

### One simulation and a scan

| model | engine | simulate ms | scan serial s | scan parallel s |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 0.661 | 0.692 | 0.134 |
| repressilator | roadrunner | 1.31 | 1.19 | 0.199 |
| repressilator | COPASI | 2.16 | 2.61 | 0.393 |
| repressilator | AMICI | 3.86 | 3.82 | 0.531 |
| repressilator | OpenCOR | 1.14 | 1.24 | 0.198 |
| demo | sbmlsim-core | 0.0739 | 0.0313 | 0.0304 |
| demo | roadrunner | 0.587 | 0.345 | 0.0677 |
| demo | COPASI | 1.51 | 1.87 | 0.278 |
| demo | AMICI | 2.91 | 2.71 | 0.404 |
| demo | OpenCOR | 0.577 | 0.556 | 0.0971 |
| midazolam | sbmlsim-core | 0.753 | 0.984 | 0.367 |
| midazolam | roadrunner | 2.18 | 1.95 | 0.332 |
| midazolam | COPASI | 20.4 | 20 | 3 |
| midazolam | AMICI | 13.7 | 13.1 | 2.49 |
| midazolam | OpenCOR | 3.23 | 3.1 | 0.527 |
| hctz | sbmlsim-core | 1.09 | 1.2 | 0.379 |
| hctz | roadrunner | 2.61 | 2.26 | 0.354 |
| hctz | COPASI | 18.3 | 17.7 | 2.54 |
| hctz | AMICI | 13.5 | 12.9 | 2.25 |
| hctz | OpenCOR | 3.19 | 2.83 | 0.432 |
| perfusion | sbmlsim-core | 79.6 | 0.654 | 0.147 |
| perfusion | roadrunner | 124 | 0.984 | 0.219 |
| perfusion | COPASI | 5.97e+04 | 381 | 69.7 |
| perfusion | AMICI | 1.32e+03 | 8.17 | 3.99 |
| perfusion | OpenCOR | 2.28e+03 | 19.3 | 4.22 |

### Relative to sbmlsim-core

| model | engine | load | one simulation | a serial scan | a parallel scan |
|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | 1 | 1 | 1 | 1 |
| repressilator | roadrunner | 22.2 | 1.98 | 1.72 | 1.48 |
| repressilator | COPASI | 61.5 | 3.26 | 3.77 | 2.93 |
| repressilator | AMICI | 28.4 | 5.84 | 5.52 | 3.96 |
| repressilator | OpenCOR | 31.9 | 1.72 | 1.79 | 1.48 |
| demo | sbmlsim-core | 1 | 1 | 1 | 1 |
| demo | roadrunner | 10.5 | 7.94 | 11 | 2.23 |
| demo | COPASI | 27 | 20.5 | 59.8 | 9.14 |
| demo | AMICI | 13.2 | 39.4 | 86.7 | 13.3 |
| demo | OpenCOR | 15.1 | 7.8 | 17.8 | 3.2 |
| midazolam | sbmlsim-core | 1 | 1 | 1 | 1 |
| midazolam | roadrunner | 8.31 | 2.9 | 1.99 | 0.903 |
| midazolam | COPASI | 68.4 | 27.1 | 20.3 | 8.17 |
| midazolam | AMICI | 15.5 | 18.1 | 13.3 | 6.78 |
| midazolam | OpenCOR |  |  |  |  |
| hctz | sbmlsim-core | 1 | 1 | 1 | 1 |
| hctz | roadrunner | 19 | 2.39 | 1.88 | 0.935 |
| hctz | COPASI | 65.4 | 16.7 | 14.7 | 6.71 |
| hctz | AMICI | 21.1 | 12.3 | 10.7 | 5.95 |
| hctz | OpenCOR |  |  |  |  |
| perfusion | sbmlsim-core | 1 | 1 | 1 | 1 |
| perfusion | roadrunner |  |  |  |  |
| perfusion | COPASI |  |  |  |  |
| perfusion | AMICI |  |  |  |  |
| perfusion | OpenCOR |  |  |  |  |
| **geometric mean of 5** | sbmlsim-core | 1 | 1 | 1 | 1 |
| **geometric mean of 5** | roadrunner | 13.8 (4) | 3.23 (4) | 2.91 (4) | 1.29 (4) |
| **geometric mean of 5** | COPASI | 52.2 (4) | 13.2 (4) | 16.1 (4) | 6.19 (4) |
| **geometric mean of 5** | AMICI | 18.7 (4) | 15.1 (4) | 16.2 (4) | 6.79 (4) |
| **geometric mean of 5** | OpenCOR | 22 (2) | 3.66 (2) | 5.64 (2) | 2.17 (2) |

### The agreement with sbmlsim-core

| model | engine | max rel. diff. | max abs. diff. | diff. / bound |
|---|---|---:|---:|---:|
| repressilator | sbmlsim-core | 0 |  | 0 |
| repressilator | roadrunner | 4.28e-12 |  |  |
| repressilator | COPASI | 4.33e-09 |  |  |
| repressilator | AMICI | 3.70e-09 |  |  |
| repressilator | OpenCOR | 1.74e-10 |  |  |
| demo | sbmlsim-core | 0 | 0 | 0 |
| demo | roadrunner | 0 | 0 |  |
| demo | COPASI | 0 | 0 |  |
| demo | AMICI | 0 | 0 |  |
| demo | OpenCOR | 0 | 0 |  |
| midazolam | sbmlsim-core | 0 | 0 | 0 |
| midazolam | roadrunner | 1.70e-08 | 0 |  |
| midazolam | COPASI | 2.52e-07 | 1.64e-23 |  |
| midazolam | AMICI | 2.56e-07 | 0 |  |
| midazolam | OpenCOR | 7.90e-08 | 0 |  |
| hctz | sbmlsim-core | 0 | 0 | 0 |
| hctz | roadrunner | 1.20e-11 | 0 |  |
| hctz | COPASI | 1.63e-08 | 2.32e-21 |  |
| hctz | AMICI | 1.63e-08 | 0 |  |
| hctz | OpenCOR | 1.26e-08 | 0 |  |
| perfusion | sbmlsim-core | 0 | 0 | 0 |
| perfusion | roadrunner | 1.03e-05 | 0 |  |
| perfusion | COPASI | 7.81e-03 | 0 |  |
| perfusion | AMICI | 1.13e-05 | 0 |  |
| perfusion | OpenCOR | 9.75e-06 | 0 |  |

Measured with python 3.14.10, sbmlsim-compare 0.1.0.dev0, sbmlsim 0.71.1 (git 7f1a80a5), sbmlsim-core 0.75.0, libroadrunner 2.12.0, python-copasi 4.49.313, amici 1.2.0, libopencor 2.20261205.0: every cell is the median of its rounds, a round the median of its timed calls after its warm ups, and the engines take turns within a model, so a change of the load of the machine which outlasts their turns reaches every engine of a comparison alike, and one which is shorter than a phase of the run can still move a single cell. The run measured 20 simulations after 3 warm ups in 8 rounds and scanned 1000 points unless the model above says otherwise, and the parallel scans ran on 8 workers.

- A cell is the median of the rounds of its model, each round the median of its timed calls: a round which was slow because the machine was doing something else moves a mean and not a median, which is why the tables report medians and no deviation.
- Comparisons require passing agreement with sbmlsim-core. OpenCOR also requires equivalent timed physical tolerance weights. The table relative to sbmlsim-core is the median of an engine divided by the median of sbmlsim-core on the same model and measure, so sbmlsim-core is exactly 1, a number above it is that many times its time and a number below it is a cell it loses. The rows `geometric mean` are the geometric mean of those ratios over the models, the mean of ratios, which does not depend on which side is the reference (a number in brackets is the models of a mean over fewer of them). The ratios are what carries from one machine to another; the seconds of the tables above belong to this one.
- `load s` is `load_model` with the model already compiled, `first compile s` the first load of that model in this process, the one which compiles it (the LLJIT of roadrunner, the module of sbmlsim-core); the runtime of sbmlsim-core is created once per process, so only the first model of a run pays it in this column. AMICI is loaded from a cache which was warmed before the measurement, so its compilation from cold, minutes per model, is not measured, and COPASI, which compiles the model on every load, and OpenCOR, which converts the model to CellML and compiles it on every load, have the same measurement twice.
- `compile s` and `instantiate s` are the compilation of the SBML into the module of sbmlsim-core and its instantiation in the runtime, which `load s` of the other engines does not break out. They are no part of `load s` of the core either, which finds the module compiled and instantiated (the engine keeps it per SBML and process), and they are part of its `first compile s`. For OpenCOR, `convert s` is the conversion of the SBML to CellML by sbml2cellml and `instantiate s` the load of the CellML in libOpenCOR with its instantiation, which compiles the code of the model; both are part of its `load s`.
- `simulate ms` is one `Simulator.simulate` at the defaults of `Simulator`, i.e. the tolerances a run has and not the tighter ones of the agreement below, which is measured in simulations of its own: every speed of this table is the speed of a run as a user gets it. `scan serial s` and `scan parallel s` are that simulation over the points of the scan on one worker and on the workers of the parallel scan below.
- The scan times are warm: every scan runs once before it is timed, so they exclude the pool of worker processes, which is kept per process and number of workers, the model every worker loads and compiles and the first batch of the threads of sbmlsim-core. A measurement which includes that first run is not the same measurement: it is several times larger for an engine whose parallel scan runs in worker processes, which carries the pool and one compilation of the model per worker, while sbmlsim-core, which starts no pool, pays only its own compilation there.
- The simulation of a model is its horizon with an equidistant output, which every engine computes alike (the steps of the integrator are each engine's own), in the time unit of the model: `repressilator` to 100 in 101 output times, its scan over `n` from 1.5 to 4.0; `demo` to 100 in 101 output times, its scan over `Km_A` from 0.5 to 2.0; `midazolam` to 1440 in 101 output times, its scan over `PODOSE_mid` from 5.0 to 100.0; `hctz` to 1440 in 101 output times, its scan over `PODOSE_hctz` from 5.0 to 100.0; `perfusion` to 60 in 101 output times, its scan over `Q_pump` from 0.0015 to 0.006. How much output a point has matters for the parallel scan of sbmlsim-core, see the workers of a parallel scan below.
- The workers of a parallel scan are 8 python processes for roadrunner, COPASI, AMICI and OpenCOR, which load the model in every worker, and for sbmlsim-core the threads of the engine inside one python process: `Simulator.run` hands the scan to the planner of sbmlsim-core, which integrates its points in batches on 8 threads of the engine (`scan_core.run_core`), so a run of the engine core starts no pool of processes at all and loads the model once. The two do not scale alike: a process runs the whole point, its integration and the python around it, while a thread of the engine integrates only and the one python process of the run assembles the result of every point itself, so the more output a point has, the less the threads gain.
- `max rel. diff.` and `max abs. diff.` are the agreement with sbmlsim-core at atol 1e-12 and rtol 1e-10: the largest difference of a column divided by the largest magnitude of that column in the core, and, for a column which is identically zero in the core, where a relative difference is undefined, the largest absolute difference. sbmlsim-core is the reference, COPASI is not bitwise reproducible across loads of a model. An empty `max abs. diff.` is a model without a column which is zero in the core. `diff. / bound` is the largest difference of a column over 2.7e-7 of its largest magnitude plus the absolute tolerance 1e-12, the criterion of the agreement: an engine agrees with the core where it is at most 1.
- Another empty cell is a measurement which was not made. The dashboard sums these phases into its own, see [What the phases measure](#what-the-phases-measure).

</div>

<!-- the end of the tables -->

## What the tables say

<!-- the run of this page, written by `scripts/benchmark/page.py` -->

The tables and the figures of this page are the run of the workflow `benchmark` measured on 2026-12-08 20:55 to 2026-12-09 04:57 UTC, the run the [dashboard](dashboard/?run=benchmark) lists as measured at the same times, pinned to the CPUs 0-7 after its wait for a quiet machine: the load average of the last minute was 5.41 when the measurement started (`docs/data/conditions.json`) and 1.43 to 10.1 during its measurements (the load every measurement records, `environment.machine.load`). It measured sbmlsim 0.71.1 (git 7f1a80a5), sbmlsim-core 0.75.0, libroadrunner 2.12.0, python-copasi 4.49.313, amici 1.2.0, libopencor 2.20261205.0 and sbml2cellml 0.6.2 (`docs/data/engines.json`).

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

- **One simulation.** The Python layer adds 0.109 ms to sbmlsim-core, 0.673 ms to roadrunner, 1.02 ms to COPASI, 4.76 ms to AMICI and 1.34 ms to OpenCOR per simulation (the median over the models of `Python − native`). On the smallest model, `demo`, sbmlsim-core simulates in 0.00324 ms in Rust and 0.0355 ms through sbmlsim, 11 times; on the largest, `perfusion`, Python ÷ native is 1.03 for sbmlsim-core, 1.02 for roadrunner, 0.992 for COPASI, 1.11 for AMICI and 1.01 for OpenCOR. The geometric mean of the overhead over the models is 1.79 for sbmlsim-core, 1.7 for roadrunner, 1.52 for COPASI, 1.6 for AMICI and 2.87 for OpenCOR.
- **The raw speed.** Native against native, relative to the Rust of sbmlsim-core on the same model: roadrunner's C++ takes 1.61 to 40.1 times its time and OpenCOR's C++ takes 1.09 to 7.86 times its time. Even through its bindings sbmlsim-core is faster than roadrunner's C++ on `repressilator`, `demo`, `midazolam` and `hctz`.
- **Loading a model.** The load is each package's own model set-up and not one operation of the engines: Python ÷ native of the load is 16.8 to 133 for sbmlsim-core, 2.04 to 6.23 for roadrunner, 1.24 to 2.66 for COPASI, 1,810 to 22,400 for AMICI and 1.01 to 1.13 for OpenCOR. sbmlsim-core through sbmlsim reads the SBML of the model and sets it up around the module the engine keeps compiled and instantiated, against the instantiation of the module on the Rust path. roadrunner reads the symbols and the units of the model in sbmlsim-compare beside the load from the cache of its JIT. COPASI imports the same SBML and compiles the model on both paths; the Python path reads the symbols and the units of the model in sbmlsim-compare and shifts the comparisons of its triggers besides. AMICI imports the extension of the model and reads and transforms its SBML to find it in the cache, where the C++ path has the model linked in and only creates it. OpenCOR loads the same CellML into libOpenCOR on both paths.

### The overhead of the Python bindings

#### Simulate: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.518 | 0.618 | 1.19 | 0.1 |
| repressilator | roadrunner | C++ | 0.836 | 1.28 | 1.53 | 0.446 |
| repressilator | COPASI | C++ | 1.16 | 2.18 | 1.87 | 1.02 |
| repressilator | AMICI | C++ | 2.42 | 4.79 | 1.97 | 2.36 |
| repressilator | OpenCOR | C++ | 0.564 | 1.11 | 1.97 | 0.55 |
| demo | sbmlsim-core | Rust | 0.00324 | 0.0355 | 11 | 0.0323 |
| demo | roadrunner | C++ | 0.13 | 0.544 | 4.19 | 0.414 |
| demo | COPASI | C++ | 0.576 | 1.49 | 2.59 | 0.914 |
| demo | AMICI | C++ | 1.53 | 2.72 | 1.77 | 1.18 |
| demo | OpenCOR | C++ | 0.0254 | 0.531 | 20.9 | 0.505 |
| midazolam | sbmlsim-core | Rust | 0.516 | 0.626 | 1.21 | 0.109 |
| midazolam | roadrunner | C++ | 1.32 | 2.05 | 1.55 | 0.727 |
| midazolam | COPASI | C++ | 14.9 | 20.7 | 1.39 | 5.82 |
| midazolam | AMICI | C++ | 9.19 | 16.4 | 1.79 | 7.23 |
| midazolam | OpenCOR | C++ | 1.23 | 3.15 | 2.57 | 1.92 |
| hctz | sbmlsim-core | Rust | 0.862 | 0.979 | 1.14 | 0.117 |
| hctz | roadrunner | C++ | 1.8 | 2.47 | 1.37 | 0.673 |
| hctz | COPASI | C++ | 14.2 | 17.5 | 1.23 | 3.24 |
| hctz | AMICI | C++ | 9.66 | 14.4 | 1.49 | 4.76 |
| hctz | OpenCOR | C++ | 1.62 | 2.97 | 1.83 | 1.34 |
| perfusion | sbmlsim-core | Rust | 74.4 | 76.9 | 1.03 | 2.54 |
| perfusion | roadrunner | C++ | 115 | 118 | 1.02 | 2.77 |
| perfusion | COPASI | C++ | 5.61e+04 | 5.57e+04 | 0.992 | -440 |
| perfusion | AMICI | C++ | 795 | 882 | 1.11 | 86.5 |
| perfusion | OpenCOR | C++ | 2.31e+03 | 2.34e+03 | 1.01 | 31.3 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 1.79 | 0.109 |
| **over 5 models** | roadrunner | C++ |  |  | 1.7 | 0.673 |
| **over 5 models** | COPASI | C++ |  |  | 1.52 | 1.02 |
| **over 5 models** | AMICI | C++ |  |  | 1.6 | 4.76 |
| **over 5 models** | OpenCOR | C++ |  |  | 2.87 | 1.34 |

#### Load: Python ÷ native

| model | engine | native | native ms | Python ms | Python ÷ native | Python − native ms |
|---|---|---|---:|---:|---:|---:|
| repressilator | sbmlsim-core | Rust | 0.0106 | 0.669 | 63 | 0.658 |
| repressilator | roadrunner | C++ | 4.1 | 25.5 | 6.23 | 21.4 |
| repressilator | COPASI | C++ | 21.3 | 56.4 | 2.66 | 35.2 |
| repressilator | AMICI | C++ | 0.00992 | 28.5 | 2.87e+03 | 28.5 |
| repressilator | OpenCOR | C++ | 11.7 | 13.1 | 1.12 | 1.36 |
| demo | sbmlsim-core | Rust | 0.0106 | 1.41 | 133 | 1.4 |
| demo | roadrunner | C++ | 3.52 | 19.1 | 5.44 | 15.6 |
| demo | COPASI | C++ | 18.5 | 47.7 | 2.58 | 29.2 |
| demo | AMICI | C++ | 0.00668 | 24.5 | 3.67e+03 | 24.5 |
| demo | OpenCOR | C++ | 11.2 | 11.8 | 1.05 | 0.541 |
| midazolam | sbmlsim-core | Rust | 0.0853 | 1.44 | 16.8 | 1.35 |
| midazolam | roadrunner | C++ | 10.1 | 20.7 | 2.04 | 10.6 |
| midazolam | COPASI | C++ | 99.3 | 152 | 1.53 | 52.9 |
| midazolam | AMICI | C++ | 0.0197 | 35.6 | 1.81e+03 | 35.6 |
| midazolam | OpenCOR | C++ | 68.5 | 77.2 | 1.13 | 8.65 |
| hctz | sbmlsim-core | Rust | 0.0593 | 1.75 | 29.6 | 1.69 |
| hctz | roadrunner | C++ | 18.4 | 50.4 | 2.74 | 32 |
| hctz | COPASI | C++ | 89.2 | 172 | 1.92 | 82.5 |
| hctz | AMICI | C++ | 0.02 | 52.8 | 2.64e+03 | 52.7 |
| hctz | OpenCOR | C++ | 49.5 | 51.3 | 1.04 | 1.77 |
| perfusion | sbmlsim-core | Rust | 1.15 | 22.7 | 19.7 | 21.6 |
| perfusion | roadrunner | C++ | 452 | 1.38e+03 | 3.05 | 927 |
| perfusion | COPASI | C++ | 6.07e+03 | 7.54e+03 | 1.24 | 1.47e+03 |
| perfusion | AMICI | C++ | 0.0512 | 1.15e+03 | 2.24e+04 | 1.15e+03 |
| perfusion | OpenCOR | C++ | 2.09e+03 | 2.11e+03 | 1.01 | 23.4 |
| **over 5 models** | sbmlsim-core | Rust |  |  | 38.3 | 1.4 |
| **over 5 models** | roadrunner | C++ |  |  | 3.57 | 21.4 |
| **over 5 models** | COPASI | C++ |  |  | 1.91 | 52.9 |
| **over 5 models** | AMICI | C++ |  |  | 4.08e+03 | 35.6 |
| **over 5 models** | OpenCOR | C++ |  |  | 1.07 | 1.77 |

### Relative to sbmlsim-core native

Cross-engine ratios require a passing native comparison with sbmlsim-core. OpenCOR also requires equivalent timed physical tolerance weights.

| model | engine | path | simulate | load |
|---|---|---|---:|---:|
| repressilator | sbmlsim-core | Rust | 1 | 1 |
| repressilator | sbmlsim-core | Python | 1.19 | 63 |
| repressilator | roadrunner | C++ | 1.61 | 386 |
| repressilator | roadrunner | Python | 2.47 | 2.4e+03 |
| repressilator | OpenCOR | C++ | 1.09 | 1.1e+03 |
| repressilator | OpenCOR | Python | 2.15 | 1.23e+03 |
| demo | sbmlsim-core | Rust | 1 | 1 |
| demo | sbmlsim-core | Python | 11 | 133 |
| demo | roadrunner | C++ | 40.1 | 331 |
| demo | roadrunner | Python | 168 | 1.8e+03 |
| demo | OpenCOR | C++ | 7.86 | 1.05e+03 |
| demo | OpenCOR | Python | 164 | 1.11e+03 |
| midazolam | sbmlsim-core | Rust | 1 | 1 |
| midazolam | sbmlsim-core | Python | 1.21 | 16.8 |
| midazolam | roadrunner | C++ | 2.56 | 119 |
| midazolam | roadrunner | Python | 3.97 | 243 |
| hctz | sbmlsim-core | Rust | 1 | 1 |
| hctz | sbmlsim-core | Python | 1.14 | 29.6 |
| hctz | roadrunner | C++ | 2.09 | 310 |
| hctz | roadrunner | Python | 2.87 | 850 |
| perfusion | sbmlsim-core | Rust | 1 | 1 |
| perfusion | sbmlsim-core | Python | 1.03 | 19.7 |
| **geometric mean of 5** | sbmlsim-core | Rust | 1 | 1 |
| **geometric mean of 5** | sbmlsim-core | Python | 1.79 | 38.3 |
| **geometric mean of 4** | roadrunner | C++ | 4.31 | 262 |
| **geometric mean of 4** | roadrunner | Python | 8.29 | 971 |
| **geometric mean of 2** | OpenCOR | C++ | 2.93 | 1.08e+03 |
| **geometric mean of 2** | OpenCOR | Python | 18.8 | 1.17e+03 |

- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI, the C++ library of libOpenCOR and a build of COPASI from the source of the wheel of python-copasi, see [Native benchmarks](native.md#copasi).
- `simulate` is the timed simulation of the model, at the settings of a run. `load` is a compiled model made ready to simulate: on the Python path `load_model` of the engine, which finds the model compiled, and on the native path the instantiation of the compiled module (sbmlsim-core), the load from the cache of the JIT (roadrunner) and the creation of the generated model (AMICI); for OpenCOR both paths are the load of the CellML in libOpenCOR with its instantiation (`instantiate`), which compiles the model, and the conversion of the SBML to CellML by sbml2cellml, which only the Python path runs, is no part of it.
- `Python ÷ native` is the overhead of the bindings, how many times the native time the Python path takes, and `Python − native` what they add per call in milliseconds. The rows `over n models` are the geometric mean of the ratios over the models, the mean of ratios, and the median of the differences.
- The last table puts every path of every engine relative to sbmlsim-core native (Rust) on the same model and phase, which is exactly 1; its rows `geometric mean` are the geometric mean over the models.
- A pair enters only when its native path agreed with its Python path bit for bit, the proof that both ran the same build on the same work (`agreement.python` of the native measurement, written by `native check`).

</div>

<!-- the end of the native paths -->

## sbmlsim-core in the browser

sbmlsim-core is also an npm package: its engine, its math library and its SBML compiler compiled to WebAssembly, the release of the same tag as the Python bindings. The native benchmark measures the same tasks on it, with the same protocol as the Rust path (the same rounds, the median of the medians of the rounds), in headless Chromium (`wasm-chromium`, a dedicated worker of a page isolated from other origins, which gives it a clock of 5 µs) and in Node (`wasm-node`), both on V8. A WebAssembly measurement enters a ratio only when it agreed with the Python path, and Chromium and Node must give the same bits, see [WebAssembly benchmarks](webassembly.md). The tables are written by `python -m sbmlsim_compare report <measurements> --wasm-page docs/benchmarks.md`.

<!-- sbmlsim-core in WebAssembly, written by `report --wasm-page` -->

<div class="benchmark-tables" markdown>

No measurement of a WebAssembly path.

</div>

<!-- the end of sbmlsim-core in WebAssembly -->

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
| COPASI (C++) | simulate | load + simulate | load + simulate | not separable | load |
| AMICI (Python) | simulate | load + simulate | not measured | not measured | load |
| AMICI (C++) | simulate | load + simulate | not measured | not measured | load |
| OpenCOR (Python) | simulate | load + simulate | load + simulate | not separable | load |
| OpenCOR (C++) | simulate | instantiate + simulate | instantiate + simulate | not separable | instantiate |

- Compile of roadrunner (Python, C++) is not separable: the LLJIT of roadrunner compiles the model inside its first load.
- Compile of COPASI (Python, C++) is not separable: COPASI compiles the model on every load.
- Compile + load + simulate of AMICI (Python, C++) is not measured: the generation and the build of the C++ of the model are not measured.
- Compile of AMICI (Python, C++) is not measured: AMICI generates and builds the C++ of the model (minutes) before the measurement, into its cache.
- Compile of OpenCOR (Python, C++) is not separable: libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML.

</div>

<!-- the end of what the phases measure -->

## The releases and the development heads

The tables above are the newest releases of the engines, the headline of this page and of the default run. The workflow `benchmark` measures the heads of the development branches of the engines as well, started by hand with `engines: develop` (`gh-axi workflow run benchmark.yml --ref develop -f engines=develop`): sbmlsim-core at the head of its default branch, libroadrunner at the head of its branch `develop`, AMICI and libOpenCOR at the heads of their default branches, each built from source on the benchmark machine with its native path from the same commit, and COPASI and sbml2cellml at their releases. Such a run is published as a run of the benchmark with the `channel` `develop` (`run.json`), which the [dashboard](dashboard/?run=benchmark-develop&tab=timings&timing=overhead) shows next to the latest run of the releases, and its measurements are committed to `docs/data/develop` (`scripts/benchmark/page.py OUT --develop DEVELOP`), from which the tables below are written; every measurement records the commit of every engine it ran (`environment.sources`, and the version of the engine with its commit). The question they answer is what the next releases change: a ratio which moves between the two columns is a change of an engine, measured the same way on the same machine.

<!-- the releases and the development heads, written by `scripts/benchmark/page.py` -->

<div class="benchmark-tables" markdown>

The releases were measured on 2026-12-09, the development heads on 2026-12-09, on the same machine and CPUs.

### The engines

| engine | path | releases | development heads |
|---|---|---|---|
| sbmlsim-core | Python | 0.75.0 | 0.75.0 (git 024c18da) |
| sbmlsim-core | Rust | 0.75.0 (git 024c18da) | 0.75.0 (git 024c18da) |
| roadrunner | Python | 2.12.0 | 2.12.0 (git daa01183) |
| roadrunner | C++ | 2.12.0 (git daa01183) | 2.12.0 (git daa01183) |
| COPASI | Python | 4.49.313 | 4.49.313 |
| AMICI | Python | 1.2.0 | 1.2.0 (git fb4f5f52) |
| AMICI | C++ | 1.2.0 | 1.2.0 (git fb4f5f52) |
| OpenCOR | Python | 2.20261205.0 | 2.20261205.0, 2.20261205.0 (git 6abd5106) |
| OpenCOR | C++ | 2.20261205.0 | 2.20261205.0 |

### The overhead of the Python bindings

| engine | native | simulate Python ÷ native, releases | simulate Python ÷ native, development heads | simulate Python − native ms, releases | simulate Python − native ms, development heads | load Python ÷ native, releases | load Python ÷ native, development heads |
|---|---|---:|---:|---:|---:|---:|---:|
| sbmlsim-core | Rust | 1.79 | 1.69 | 0.109 | 0.0933 | 38.3 | 36.2 |
| roadrunner | C++ | 1.7 | 1.66 | 0.673 | 0.447 | 3.57 | 3.48 |
| COPASI | C++ | 1.52 | 1.47 | 1.02 | 2.32 | 1.91 | 1.9 |
| AMICI | C++ | 1.6 | 1.42 | 4.76 | 1.81 | 4.08e+03 | 4.56e+03 |
| OpenCOR | C++ | 2.87 | 2.94 | 1.34 | 1.5 | 1.07 | 1.08 |

### Relative to sbmlsim-core native

| engine | path | simulate, releases | simulate, development heads | load, releases | load, development heads |
|---|---|---:|---:|---:|---:|
| sbmlsim-core | Rust | 1 | 1 | 1 | 1 |
| sbmlsim-core | Python | 1.79 | 1.69 | 38.3 | 36.2 |
| roadrunner | C++ | 4.31 | 4.15 | 262 | 247 |
| roadrunner | Python | 8.29 | 7.89 | 971 | 881 |
| OpenCOR | C++ | 2.93 | 2.69 | 1.08e+03 | 951 |
| OpenCOR | Python | 18.8 | 17.5 | 1.17e+03 | 1.04e+03 |

### The engine benchmark relative to sbmlsim-core

| measure | engine | releases | development heads |
|---|---|---:|---:|
| load | sbmlsim-core | 1 | 1 |
| load | roadrunner | 13.8 | 13.8 |
| load | COPASI | 52.2 | 52.2 |
| load | AMICI | 18.7 | 18.6 |
| load | OpenCOR | 22 | 22.1 |
| one simulation | sbmlsim-core | 1 | 1 |
| one simulation | roadrunner | 3.23 | 3.42 |
| one simulation | COPASI | 13.2 | 13.9 |
| one simulation | AMICI | 15.1 | 13.3 |
| one simulation | OpenCOR | 3.66 | 3.79 |
| a serial scan | sbmlsim-core | 1 | 1 |
| a serial scan | roadrunner | 2.91 | 3.06 |
| a serial scan | COPASI | 16.1 | 16.8 |
| a serial scan | AMICI | 16.2 | 14 |
| a serial scan | OpenCOR | 5.64 | 5.79 |
| a parallel scan | sbmlsim-core | 1 | 1 |
| a parallel scan | roadrunner | 1.29 | 1.28 |
| a parallel scan | COPASI | 6.19 | 6.19 |
| a parallel scan | AMICI | 6.79 | 5.62 |
| a parallel scan | OpenCOR | 2.17 | 2.12 |

- Both runs are the same procedure on the same machine: `scripts/benchmark/run.sh` with `BENCHMARK_ENGINES=release` and `develop`. The development heads are the head of the default branch of sbmlsim-core, of the branch `develop` of roadrunner and of the default branches of AMICI and of libOpenCOR at the time of the run, each built from source with its native path from the same commit (roadrunner and its harness with `-march=x86-64 -ffp-contract=off`, AMICI with `-ffp-contract=off`); COPASI and sbml2cellml, the converter of OpenCOR, are their releases in both.
- Every number is the geometric mean over the models of a ratio of two medians of the same run, as in the tables of the releases above; `Python − native` is the median over the models.
- A pair of the native benchmark enters only when its native path agreed with its Python path bit for bit; an engine whose development head did not build or did not agree has no number in its column.

</div>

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

[**Open the sweep in the dashboard**](dashboard/?run=benchmark&tab=sweep){ .md-button .md-button--primary }

The dashboard draws it twice: the seconds, which say what a simulation costs, and the same lines each divided by its own time at 64 output times, which say how an engine scales whatever its constant cost, with the factor from the smallest count to the largest below them.

Every table above measures one output grid, 101 output times, which says nothing about how an engine scales with the output. The sweep measures the timed simulation of every model of the benchmark at **8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096 and 8192 output times** and publishes each count as a dataset of its own (`sweep-8` to `sweep-8192` of the [dashboard](dashboard/?run=benchmark)), so a reader sees a line per engine and path over the output count and reads off where an engine stops being cheap. The counts above 1024 are where the output, and not the integration, is most of the cost: that is where a simulator which does per-row work beyond writing the row shows it.

It measures `simulate` and nothing else. A load and a compilation do not depend on the output at all, and a scan depends on its points as well as on the grid, so neither belongs in a figure of the output times; the [cold and warm scans](#a-cold-scan-and-a-warm-scan-are-different-measurements) and the [scan over the grid](#the-width-of-the-output-grid) below stay what they are. Every count is a dataset of its own because the published data keys an entry by its dataset, model, engine and path: one model measured at eight counts under one dataset would be one entry and seven silently dropped repeats. The counts are warm measurements, in rounds after warm ups as the benchmark is, so they are not pooled with the cold runs of the corpora.

An engine which fails to simulate a model at one count, e.g. AMICI which gives up an integration with `AMICI_TOO_MUCH_WORK`, is a failed measurement of that count and engine (outcome `simulation_error`, as a run of the corpora which fails), a gap in its line: the other engines and counts are measured, and the benchmark ends as it does without it. The same holds for every table above, where a failed cell keeps what was measured before it failed and its note says why.

```bash
# the sweep, a corpus per count, next to the benchmark above
uv run --no-sync python -m sbmlsim_compare.benchmark --sweep --measurements results/benchmark
```

<!-- the sweep over the output times, written by `report --sweep-page` -->

The timed simulation of every model at 8, 16, 32, 64, 128, 256, 512 and 1024 output times, the measurement of the sweep (`benchmark --sweep`). Both axes are logarithmic, so an engine whose cost is the output is a straight line of slope one and one which does not depend on the output is flat.

![The timed simulation over the output times](images/benchmarks/sweep.svg)

The factor from 8 to 1024 output times, 128 times the output:

| model | sbmlsim-core | roadrunner | COPASI | AMICI | OpenCOR |
| --- | ---: | ---: | ---: | ---: | ---: |
| repressilator | 1.38 | 2.57 | 4.33 | 7.31 | 2.35 |
| demo | 1.85 | 4.25 | 5.59 | 16.96 | 3.82 |
| midazolam | 2.23 | 5.99 | 2.32 | 27.04 | 2.32 |
| hctz | 1.64 | 3.88 | 2.05 | 19.91 | 2.02 |
| perfusion | 1.26 | 1.91 | 1.11 | 29.66 | 1.13 |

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
