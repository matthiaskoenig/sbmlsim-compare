# Native benchmarks

The engine core of sbmlsim is a set of Rust crates of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), which sbmlsim drives through their Python bindings, libroadrunner is a C++ library, which sbmlsim-compare drives through its Python bindings, AMICI generates the C++ of a model, which it runs with its C++ runtime and which sbmlsim-compare drives through the Python bindings of AMICI, and libOpenCOR is a C++ library, which sbmlsim-compare drives through its Python bindings on the CellML sbml2cellml converts the SBML to. The native benchmark measures the same simulation through the Python layer and natively, for the four engines, so the difference of two paths of an engine is what its Python layer costs, and the agreement of their outputs, bit for bit, proves that they measured the same thing. The page of the [benchmark](benchmarks.md#the-native-paths-and-the-python-bindings) reports the result:

| engine | path | what runs | measurement |
| --- | --- | --- | --- |
| `core` | `python` | `Simulator.simulate` of sbmlsim, the path of the [Python benchmark](benchmarks.md) | `<out>/<corpus>/core/python/<model>.json` |
| `core` | `rust` | `sbmlsim-compare-native` of `native/rust`, on the crates of sbmlsim-core | `<out>/<corpus>/core/rust/<model>.json` |
| `roadrunner` | `python` | `Simulator.simulate` of sbmlsim-compare, its executor of roadrunner | `<out>/<corpus>/roadrunner/python/<model>.json` |
| `roadrunner` | `cpp` | `sbmlsim-compare-cpp` of `native/cpp`, on the C++ API of libroadrunner | `<out>/<corpus>/roadrunner/cpp/<model>.json` |
| `amici` | `python` | `Simulator.simulate` of sbmlsim-compare, its executor of AMICI | `<out>/<corpus>/amici/python/<model>.json` |
| `amici` | `cpp` | `sbmlsim-compare-amici` of `native/amici`, the generated C++ of the model with the C++ runtime of AMICI | `<out>/<corpus>/amici/cpp/<model>.json` |
| `opencor` | `python` | `Simulator.simulate` of sbmlsim-compare, its executor of OpenCOR | `<out>/<corpus>/opencor/python/<model>.json` |
| `opencor` | `cpp` | `sbmlsim-compare-opencor` of `native/opencor`, on the C++ library of the release of libOpenCOR of the Python path | `<out>/<corpus>/opencor/cpp/<model>.json` |

Every path writes the [measurement JSON](measurement.md) `measurement/1`, with the task it measured (`task`) and the output of every simulation of the task (`outputs`).

## The run

```bash
# the tasks of a model set: benchmark (the five models of the Python benchmark),
# dosing (their doses during a simulation), complex-models (the catalogue of the
# variants of the committed models of pkdb_models) or biomodels
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --out tasks

# the Python paths of the engine core, of roadrunner, of AMICI (the extra `amici`) and of
# OpenCOR (the extra `opencor`), which write the replays of the calls of AMICI and of the
# runs of libOpenCOR beside their measurements
uv run --no-sync python -m sbmlsim_compare native python tasks --out results

# the Rust path and the C++ path, built as below
native/rust/target/release/sbmlsim-compare-native --out results tasks
native/cpp/build/sbmlsim-compare-cpp --out results tasks
# the C++ path of AMICI, a harness built per model against the model of the Python path
uv run --no-sync python -m sbmlsim_compare native amici tasks --out results
# the C++ path of OpenCOR, on the C++ library of the installed release of libOpenCOR
uv run --no-sync python -m sbmlsim_compare native opencor tasks --out results

# the equivalence check, which writes the agreements into the measurements
uv run --no-sync python -m sbmlsim_compare native check results --tasks tasks --out results/native.md \
    --engines core roadrunner amici opencor
```

The measurements of the native benchmark go into a directory of their own: the Python path writes the files the Python benchmark writes for the same model, and neither the page of the Python benchmark nor the baselines of the corpora read a measurement of the native benchmark. `python -m sbmlsim_compare report results` summarizes them with a row per engine and path, and `python -m sbmlsim_compare agreement <package> results` shows an engine on a native path as a column of its own, e.g. `core (rust)` or `roadrunner (cpp)`.

## The tasks

A task is one simulation of one model, written by Python and read by both native paths, a directory `<corpus>/<model id>/` of `model.xml`, `roadrunner.xml` and `task.json` (`nativetask/1`, `sbmlsim_compare.native.tasks`):

- `model.xml` is the SBML the engine core compiles, the SBML of the model with the parameters sbmlsim adds (`SBMLModel.engine_sbml`), and `sbml.sha256` its sha256;
- `compile` are the options the Python path compiles with (`optimize`, `jacobian` and the analytic parameter Jacobian of `compile_sbml`);
- `measure` is how every phase is timed: `repetitions` timed calls after `warmups` untimed ones make a round, and the phase is the median of `rounds` rounds;
- `times`, `selections`, `preinit` and `states` are the output times, the selections, the values before the initialization and the states of the absolute tolerance vector of the engine core, in its order; `preinit` and `states` are for information, a reader of the task, since neither native path reads them (the request of a simulation carries the values before the initialization and the tolerance of every state, the C++ path reads its `roadrunner` block);
- `simulations` has two simulations, the ones of the Python benchmark of a model: `timed`, at the settings of a run (the defaults of `Simulator`: rtol 1e-10 and the absolute tolerance `AbsoluteTolerance()` of sbmlsim), which every path times, and `agreement`, at atol 1e-12 and rtol 1e-10, where the engines agree. Each has the settings of the integrator of the engine core (the relative tolerance, the absolute tolerance of every state, the steps and the step sizes) and the request of `simulation/1` which sbmlsim sends to the engine for it;
- `roadrunner` is the Python path of roadrunner on the same simulation, which the C++ path executes again: the SBML that path compiles (`roadrunner.xml`, the SBML of the model with the helper parameters of its initial assignments, `RoadrunnerSBMLModel.loaded_sbml`), the optimization level of LLJIT it compiled the model at (`jit_optimization`, `O2` unless `SBMLSIM_JIT_OPTIMIZATION` sets another), the selections, per simulation every setting of CVODE as that path set it, read back from roadrunner, and the segment plan of the simulation (`segments`), or the reason the harness does not execute it (`unsupported`).

The request of the engine core is the one sbmlsim builds for the plan of the simulation (`simulation_plan`, then `executor_core.request_of`, a name outside the stable API of sbmlsim, see [The public API of sbmlsim](public-api.md)). A task is only written when that request, simulated once more on the engine of the bindings, gives the output of `Simulator.simulate` bit for bit, so the request is the simulation the Python path runs; a model without a task is listed with its reason in `<corpus>/tasks.json`.

The segment plan (`sbmlsim_compare.native.segments`) is engine neutral: the plan of the simulation written down as the steps the executor of roadrunner takes, with every number it sets and every choice it makes from the symbols of the model resolved. `local_time` is whether the segments are integrated from the time 0 of the engine (a model whose math does not read the time); `initialize` the values before the initialization in the order the model of roadrunner sets them (a value of a target, a compartment which keeps the concentrations of the species it names, and the initial assignments which read a changed entity, evaluated again from their helper parameter); `steady_state` the pre-equilibration with its tolerances, its longest time and the states whose rates of change must vanish; `changes` the numbers at absolute times, in the order the executor applies them (the compartments with the concentrations they keep, then every other target); `times`, `start`, `end` and `time_shift` of the output. The harness does not execute a model with events (the executor of roadrunner fires them itself), the steps of the integrator as the output, a steady state after the end, a value which is a formula, or a model with an entity named `time`; such a task is `unsupported` on the C++ path with its reason, and the check counts them per corpus.

The model set `dosing` gives the changes and the steady state something to do: an oral dose of HCTZ repeated twice, one of midazolam every six hours (three doses at output times, two rows at each), and a dose of HCTZ after the steady state of its electrolytes, with the selections of the dose, the venous concentrations and the excretion.

A task carries the sha256 of its content, the canonical JSON of every field but `sha256`, which includes the sha256 of its two SBMLs, and every measurement records it. The Python path builds the task of its model again before it measures and refuses a task file of another sha256: a task written by another version of a package is written again, never measured as it is.

## The paths

**Python, engine core.** `compile`, `compile_sbml` of the bindings with the options of the task; `instantiate`, the load of the compiled module into the runtime of sbmlsim; `load`, `load_model` in the engine core, which finds the model compiled (the `load s` of the Python benchmark); and `simulate`, `Simulator.simulate` of the timed simulation, the whole path of sbmlsim: the plan, the request, the simulation on the engine and the result.

**Rust.** `sbmlsim-compare-native` runs the engine path of the bindings, call for call: `sbmlsim_compiler::compile` with the options of the task (`compile`), `Runtime::load` into the runtime of the embedded engine without a deadline and with the persistent cache of wasmtime, as `sbmlsim.model.model_core.runtime` creates it (`instantiate`), one instance of the native engine (`LoadedModel::instantiate_native`), on which the request of the timed simulation is simulated (`simulate`); `runtime` is the creation of the runtime, once per process. It links mimalloc as its global allocator, as the bindings do on every platform but macOS, since the compiler and the load allocate on their hot path. The difference of the two paths of the engine core is therefore its Python layer: the bindings for `compile` and `instantiate`, sbmlsim for `simulate`.

**Python, roadrunner.** `load`, `load_model` in roadrunner, which finds the model compiled in the cache of roadrunner, and `simulate`, `Simulator.simulate` of sbmlsim-compare of the timed simulation: the plan and its executor of roadrunner, which resets the model to the model as loaded, sets the values before the initialization and integrates every segment.

**Python, AMICI.** `load`, `load_model` in AMICI, which imports the model AMICI compiled into the cache of sbmlsim-compare, and `simulate`, `Simulator.simulate` of sbmlsim-compare of the timed simulation: the plan, the executor of AMICI, which initializes the model, fires the events and integrates the segments with AMICI, and the result. One simulation of the task is recorded call for call (`sbmlsim_compare.native.amici_path.recording`): every call into AMICI in its order with every number it set, read back from AMICI right before it integrated, written as the replay of the task (`amicireplay/1`, `<out>/<corpus>/amici/python/<model>.replay`, every number a hexadecimal float). A call is `simulate`, a new solver of the model with the relative and the absolute tolerance, the most steps and the largest step of the Python path, the free parameters, the start time, the initial state and the output times, then `run_simulation`, or `initial_state`, the free parameters at the start time 0 without an initial state of its own, then `get_initial_state`. The output of the path (`timed`) is the output of every call: the time, the index of the call and the states and the expressions of AMICI of every row.

**C++, AMICI.** `sbmlsim-compare-amici` (`native/amici`) is built per model (`python -m sbmlsim_compare native amici`, into `native/amici/build/<model>` unless `--build` names another directory) against the static library of the model which the build of the extension of the Python path wrote (`build_model_ext/lib<model>.a`) and the `libamici.a` of the installed package of AMICI, with `-ffp-contract=off` as AMICI and its models are compiled, so both paths run the same object code. It replays the calls of the replay: `load` is the creation of the generated model (`get_model`), `simulate` every call of the timed simulation, timed as every path is, and its output is the output of every call, read back by Python bit for bit, which writes the measurement. Both measurements record the sha256 of the static library of the model as `engine.options` (`model_library`), so the check proves that the C++ path linked the library of the extension of the Python path. The difference of the two paths is what sbmlsim-compare's executor and the bindings of AMICI add to the calls of AMICI: the plan, the events of the model, the reading of the selections and the conversion of the vectors of AMICI.

**Python, OpenCOR.** `load`, `load_model` in OpenCOR, the conversion of the SBML to CellML by sbml2cellml and the load of the CellML in libOpenCOR, and its two steps, `convert` (sbml2cellml alone) and `instantiate` (the CellML read into a document of libOpenCOR and instantiated, which compiles the model), and `simulate`, `Simulator.simulate` of sbmlsim-compare of the timed simulation: the plan, the executor of OpenCOR with every run of libOpenCOR and the result. One simulation of the task, after one which is not recorded (a document of a pre-initialization, which the first simulation converts and keeps, is then one of the replay as in the timed simulations), is recorded run for run (`sbmlsim_compare.native.opencor_path.recording`): every call of `model_opencor.run_document` with the document it ran, its changes as the text libOpenCOR read, its times and the settings of CVODE, written as the replay of the task (`opencorreplay/2`, `<out>/<corpus>/opencor/python/<model>.replay`, every number a hexadecimal float) beside the CellML of every document it ran (`<model>.<k>.cellml`, the first the model as loaded). The path independently records the timed run and a second run with the benchmark's agreement tolerances. The paired files are `<model>.replay` and `<model>.agreement.replay`. Both outputs contain the task's requested SBML columns and output rows, in the same order and units as the other simulators. During recording, each output row retains its source run and sample through pre-simulation, changes and grid selection.

**C++, OpenCOR.** `sbmlsim-compare-opencor` (`native/opencor`) is built against the C++ library of the release of libOpenCOR the Python path runs, which `native/opencor/fetch_libopencor.sh` downloads from the release of libOpenCOR on GitHub (checked against the sha256 GitHub records for it; the request to the API of GitHub sends `GITHUB_TOKEN` when it is set, and the workflows keep the library in their cache per release), with `-march=x86-64 -ffp-contract=off` as the other harnesses. It reads the CellML the Python path converted, since sbml2cellml converts in Rust through its Python bindings, which the C++ path does not call: `instantiate` is the load of the CellML of the model into a document and its instantiation, as on the Python path, and `simulate` the replay of every run of the timed simulation on the documents it loaded before; its timed work includes materializing the selected rows and columns, including amount and concentration conversions. The C++ harness runs the separately recorded agreement phase once after the timers finish, reusing compiled documents with identical CellML. Python checks both results against its own simulation of each phase. Missing, swapped or stale phase replays must be regenerated with the Python native path. Both measurements record the version of libOpenCOR as `engine.options` (`libopencor`), so the check proves that the C++ path linked the library of the release of the Python path. The difference of their `simulate` is what sbmlsim-compare's executor and the Python bindings of libOpenCOR add to the runs, and their `instantiate` is the same code; the conversion is measured on the Python path alone. libOpenCOR compiles the code of a model itself, with its LLVM for the host CPU, on both paths alike.

**C++.** `sbmlsim-compare-cpp` loads `roadrunner.xml` with LLJIT at the optimization level of the task, the level the Python path of roadrunner compiled the model at, which both record as `engine.options.jit_optimization`, the first load of the process (`first_compile`, which compiles the model) and the loads after it (`load`, which find it compiled), gives CVODE every setting of the simulation of the task, and executes the segment plan as the executor of the Python path does: after a simulation the parameters and compartments which differ from the model as loaded are set back, the model is reset without its events and every value which differs from the model as loaded is set back; the actions of `initialize` follow and the events at the time 0 fire (the time of the model before 0, a restart of the integrator at 0); then the steady state, and the segments between the changes, each integrated with exact output at its times (in its local time where `local_time` holds), a change applied at its time and the state before it and after it two rows of the output (`simulate`).

Every phase of every path is measured the same way, a round being the median of its timed calls and the phase the median of the rounds, the method of the [engine benchmark](benchmarks.md#the-run) (`Measurement(median, rounds)` of `sbmlsim_compare.benchmark`).

## The equivalence check

`python -m sbmlsim_compare native check <measurements> --tasks <tasks>` groups the measurements by corpus and model. Every native path is compared with the Python path of its own engine on the same task:

- the measurement exists (`missing` otherwise) and records the sha256 of the task file, whose content and SBMLs are checked;
- its output has the columns of the reference, i.e. the same selections, and the same output times;
- it agrees with the reference by the native rule, on every simulation of the task: every value bit for bit equal where both ran on glibc, and within a relative 1e-7 of the reference elsewhere, the rule of the tests of sbmlsim-core, whose native engine takes `pow` of the C library;
- it compiled the model with the options of the reference (`engine.options`, the optimization level of the JIT of roadrunner, also the level of the task): two levels can give outputs equal bit for bit while their timings measure other code, so a mismatch `differs`;
- it has the status of the reference; a task the harness does not execute is `not_compared`, and the check counts these per corpus with their reasons.

The C++ path of AMICI is compared with the Python path of AMICI on its output `timed`, the output of every call of the replay, by the native rule; AMICI is an extra, so its paths are checked when `--engines` names it (`--engines core roadrunner amici`), and a task the Python path of AMICI did not simulate has no replay and is `not_compared`. The C++ path of OpenCOR is compared with the Python path of OpenCOR alike, on both requested SBML outputs and the version of libOpenCOR (`--engines ... opencor`); the native check also writes the scaled `agreement.core` for the C++ agreement output when the matching core reference is available. The two paths agree bit for bit on the five models of the benchmark and the three dosed simulations (the C++ library of a release of libOpenCOR is built by the same workflow as its wheel).

The Rust path must run the build of the engine of the bindings of the Python path: the tag of the crates in `native/rust/Cargo.toml` and `Cargo.lock` is the version of sbmlsim-core in `uv.lock`, which `tests/native/test_pin.py` checks, and a Rust path of another build `differs`. The runs of the corpora and of the benchmark move the lock to the newest release of sbmlsim-core and pin the crates to its tag (`native/rust/pin.sh v<version>`), so the Rust path is always the build of the bindings of the run, the newest release, as sbmlsim follows the head of its branch on the Python side. Only with `--allow-other-build`, for a Rust path built on another revision by hand (e.g. `native/rust/pin.sh develop`), is it compared by the scaled criterion on the simulation `agreement`, and its row says so. The C++ path runs the build of libroadrunner of the Python path: locally the commit of the pin (below), in the run the commit of the wheel it installed.

The agreement of the C++ path with the engine core is no equivalence of two paths but one of two engines: it is the scaled criterion of the Python benchmark (the largest difference of a column over its largest magnitude in the core at most 2.7e-7, a column which is zero in the core within the absolute tolerance 1e-12, see [Measurements](measurement.md)) on the simulation `agreement`, and its outcome per model (`pass`, `differs`, `not_compared`) is recorded in a baseline per engine and path, `baselines/native/<corpus>/roadrunner-cpp.json`, written with `--write-baselines`, with the largest relative and absolute difference and their column of every model (`differences`) and a list of models whose outcome is no finding (`unstable`, empty). A known difference is therefore a recorded `differs`, e.g. the large model of the benchmark (7.49e-6 in `BUF_out`, the difference the Python benchmark reports for roadrunner); an outcome other than the baseline's is a finding (`changed`), and so is a difference which grows beyond ten times (`GROWTH`) its recorded size, or the criterion where it recorded less; a model the baseline does not have is `new`. `--write-baselines` refuses a check with a difference of two paths (`missing`, `differs`) or without a comparison, since such a difference is a finding and never a baseline, and merges a run into the baseline of its corpus at the same version, so a run of some models keeps the others; a baseline of another version is replaced, and so are the models of a run of every model of its set (the index of the tasks says `complete`), so a model which left the set is dropped also where the version of the set stays (the benchmark, the dosed simulations). The baselines of the benchmark (4 of 5 pass), of the dosed simulations (3 of 3) and of the catalogue of the committed complex models (6 of 6 pass; the liver of a machine perfusion has no task, its request does not give the output of `Simulator.simulate` bit for bit) are committed; BioModels has none yet, so its rows are `new` until a run writes one (`--write-baselines` on its measurements).

A comparison of the C++ path with the Python path of roadrunner which differs for a reason outside this package is listed by hand in `native_unstable` of the baseline of its corpus, by model with its `reason` and the `issue` which tracks it. Such a comparison is `unstable`, which fails no check, and the reason is carried by the row of the check, by the measurement (`agreement.python.unstable`) and by the published result, which the dashboard shows as `unstable` with the reason as its message. `--write-baselines` keeps the list. The list is empty. Perfusion of the benchmark was on it from libroadrunner 2.12.0.dev757 on, its C++ path up to a relative 2.1e-4 (absolute 3.4e-7) from the Python path on the hosted runners of GitHub, and 37 entries of BioModels up to 0.11, while a workstation agreed bitwise. The cause was the compiler of the runner and not roadrunner ([issue #20](https://github.com/matthiaskoenig/sbmlsim-compare/issues/20)): `ubuntu-latest` is Ubuntu 26.04 with the architecture variant `amd64v3`, whose gcc 15 targets `x86-64-v3` by default and contracts a multiplication and an addition into a fused multiply-add (`-ffp-contract=fast`, the default of GNU C and C++), while the wheel is compiled by gcc 11 of manylinux at the baseline `x86-64` without one. `build_roadrunner.sh` therefore compiles libroadrunner and the harness with `-march=x86-64 -ffp-contract=off` (see below), and the C++ path agrees with the Python path bitwise on every machine, whatever its CPU.

A finding (`missing`, `differs`, `changed`) fails the check (exit code 1), and so does a run in which nothing was compared; it never becomes a baseline by itself. The table of the check has a row per model, path and reference with the agreement and the medians of the phases, the tasks a native path did not simulate counted per corpus, and the median ratio of the timed simulation of the Python path of each engine over its native path. The check writes `agreement.python` (against the Python path of the same engine) and `agreement.core` (against the engine core) into the measurements of the native paths.

**Why the two paths of roadrunner agree bit for bit.** A first harness reset the model with `reset(ALL)` and gave CVODE the absolute tolerance vector the engine core computes, mapped by the ids of the states. It agreed with the Python path of roadrunner bit for bit on every model and simulation of the benchmark but one, the timed simulation of HCTZ, by 2.0e-14 relative. The cause is the tolerance vector: for the concentration species of a compartment of the model, the absolute tolerance (the tolerance of a concentration times the initial volume) is 2.8192964601769908e-12 in the engine core and 2.819296460176991e-12 in the Python path of roadrunner, one unit in the last place apart, which moves a step of CVODE. The harness now gives CVODE every setting the Python path of roadrunner set, read back from roadrunner, loads the SBML that path compiles and executes its executor, so no difference of a setting, of the SBML or of the order of the calls is left between the two.

## The builds

**Rust.** `native/rust` is a Cargo package on the crates `sbmlsim-abi`, `sbmlsim-compiler` and `sbmlsim-host` (with the feature `native`) of sbmlsim-core, pinned by the tag of the release whose bindings the Python path runs (`uv.lock`), v0.69.1, with the toolchain of sbmlsim-core (`rust-toolchain.toml`). The build of `sbmlsim-host` builds the engine for `wasm32-wasip1`, which needs the [wasi-sdk](https://github.com/WebAssembly/wasi-sdk) (34.0, as sbmlsim-core's continuous integration), in `native/rust/target/wasm-build`:

```bash
export WASI_SDK_PATH=$HOME/tools/wasi-sdk-34.0-x86_64-linux
cargo build --release --manifest-path native/rust/Cargo.toml
cargo test --release --manifest-path native/rust/Cargo.toml
# the release of sbmlsim-core the bindings run, as the runs pin it after moving the lock
native/rust/pin.sh "v$(uv run --no-sync python -c "from importlib.metadata import version; print(version('sbmlsim-core'))")"
```

The binary records in every measurement the version of the crates with the commit cargo locked (`engine.version`, e.g. `0.51.1 (git 5ddd0c6d)`, and `environment.sources["sbmlsim-core"]` with the requested tag or branch) and the commit of sbmlsim-compare it was built from, with whether the checkout had changes (`build.rs`).

**C++.** The wheels of libroadrunner on the index of the builds of `develop` carry the Python module only, no headers and no shared library, so the C++ path builds libroadrunner from source: `native/cpp/build_roadrunner.sh` clones [sys-bio/roadrunner](https://github.com/sys-bio/roadrunner) at a pinned commit and runs its own build script (`scripts/build_roadrunner.sh`) against the prebuilt dependencies and LLVM its continuous integration uses, into `~/.cache/sbmlsim-compare/roadrunner/<commit>` (about 1 GB, a few minutes on 20 cores). The pinned commit is edc2a7bb, the build 2.12.0.dev757 of the wheel the Python path of roadrunner runs (`uv.lock`), so the C++ path and the Python path of roadrunner simulate with the same roadrunner. `python -m sbmlsim_compare native roadrunner-commit` gives the commit of the installed wheel from its release on matthiaskoenig/roadrunner-wheels, which a run of the workflow builds. Every C and C++ compilation of the build and of the harness has the flags `-march=x86-64 -ffp-contract=off` (`FLAGS` of `build_roadrunner.sh`, `-ffp-contract=off` alone on another architecture): no fused multiply-add which the compiler contracts, and the baseline of every x86-64 CPU, so a build computes the same numbers as the wheel wherever it was built and runs on every runner it is restored on. The default compiler of a hosted runner (gcc 15 of Ubuntu 26.04 at `x86-64-v3`) contracts without them. The flags are written to `FLAGS` next to the install, `native/cpp` compiles the harness with them and refuses an install without the file, and a workspace whose install has other flags is built again, as the cache of a run of the workflow is keyed by the script. The harness reads and writes JSON with [nlohmann/json](https://github.com/nlohmann/json) 3.12.0, pinned by its sha256:

```bash
native/cpp/build_roadrunner.sh
W=~/.cache/sbmlsim-compare/roadrunner/edc2a7bb292cdf1879a542a613813718ce3eeb73
cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
    -DROADRUNNER_INSTALL_PREFIX=$W/install -DLLVM_INSTALL_PREFIX=$W/llvm
cmake --build native/cpp/build
# the harness itself against the Python path of roadrunner
SBMLSIM_COMPARE_CPP=$PWD/native/cpp/build/sbmlsim-compare-cpp uv run --no-sync pytest -n 0 tests/native/test_cpp_harness.py
```

Every measurement of the C++ path records the version of libroadrunner with its commit (`engine.version`, e.g. `2.12.0 (git edc2a7bb)`) and the requested revision, which `build_roadrunner.sh` writes next to the install, and the commit of sbmlsim-compare the harness was configured from.

**C++, AMICI.** Nothing beyond the extra `amici` and CMake: the package of AMICI installs its static library, its headers and its CMake configuration (`amici/_installation`), and the model AMICI compiled for the Python path keeps the static library and the headers of its generated code in the cache of sbmlsim-compare, so `native amici` configures and builds a harness per model in seconds:

```bash
uv sync --extra dev --extra amici
uv run --no-sync python -m sbmlsim_compare native amici tasks --out results --build native/amici/build
# the harness of the repressilator against the Python path of AMICI
uv run --no-sync pytest -n 0 tests/native/test_amici_path.py
```

**C++, OpenCOR.** Nothing beyond the extra `opencor` and CMake: `native opencor` downloads the C++ library of the installed release of libOpenCOR into `native/opencor/libraries` (`--libraries`) and builds the harness against it in seconds (`--build`). The benchmark on the development heads of the engines builds the C++ library from the commit of libOpenCOR whose Python bindings uv builds (`native/opencor/build_libopencor.sh`, `--library`):

```bash
uv run --no-sync python -m sbmlsim_compare native opencor tasks --out results --build-only
# the harness of the demo against the Python path of OpenCOR, with the download
uv run --no-sync pytest -n 0 -m network tests/native/test_opencor_path.py
```

<h3 id="copasi">COPASI</h3>

COPASI has no native path. The wheel of python-copasi carries its SWIG extension with COPASI linked into it, and no library of COPASI and no headers, so a C++ path needs a build of COPASI and of its dependencies (copasi-dependencies) at the commit of the wheel, which its release does not record. And the Python path of COPASI is no sequence of calls a replay could record: sbmlsim-compare drives COPASI through its object model (the initial values of the model, `applyInitialValues`, `updateInitialValues`, the compilation of the model and a trajectory task per segment, with every value read back through the API), so a C++ path would have to write the executor of COPASI again call for call, as the C++ path of roadrunner writes the executor of roadrunner, and prove it bit for bit against a build of COPASI which is not the one of the wheel. `CopasiSE`, the command line of COPASI, is no such path either: it starts a process, reads a CPS file and runs a whole task, other work than one simulation of the Python path. [#40](https://github.com/matthiaskoenig/sbmlsim-compare/issues/40) tracks a C++ path of COPASI.

## Continuous integration

A pull request builds the Rust path (its target cached per lock, toolchain, build script and wasi-sdk, never restored from another revision of sbmlsim-core, whose engine for wasm32 the build script does not rebuild, and the sources of the crates cached apart), lints and tests it, and runs four models of the benchmark (all but the large one) and the dosed simulations through the Python paths, the Rust path and the C++ path of OpenCOR, with the equivalence check of both. The run of the corpora (`corpora.yml`, on demand) builds both native paths on the newest versions, the Rust path on the release of sbmlsim-core its lock resolved (the newest) and libroadrunner at the commit of the wheel the Python path installed (cached per commit), tests the harness against the Python path of roadrunner, and runs the benchmark, the dosed simulations, the complex models and BioModels through the four paths and the check, against the baselines of `baselines/native`.

## The fixtures of the tests

The tests of the native paths read committed tasks and measurements (`tests/data/native`): the task of the repressilator of the benchmark and of the repeated dose of midazolam, and their measurements on the four paths. A test of the Python path writes the tasks again and requires their committed sha256, and the tests of the Rust binary compare its outputs with the committed ones bit for bit, so a change of sbmlsim, of sbmlsim-core or of a setting roadrunner reads back (a newer build of libroadrunner) which changes a task or an output needs the fixtures written again, on glibc, with the Rust path and the C++ path built as above:

```bash
rm -rf tests/data/native
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --models repressilator --out tests/data/native/tasks
uv run --no-sync python -m sbmlsim_compare native tasks dosing --models midazolam_repeated --out tests/data/native/tasks
uv run --no-sync python -m sbmlsim_compare native python tests/data/native/tasks --out tests/data/native/measurements
native/rust/target/release/sbmlsim-compare-native --out tests/data/native/measurements tests/data/native/tasks
native/cpp/build/sbmlsim-compare-cpp --out tests/data/native/measurements tests/data/native/tasks
uv run --no-sync python -m sbmlsim_compare native check tests/data/native/measurements --tasks tests/data/native/tasks
```

The check must pass before the fixtures are committed.

## The measurement

The native paths of the five models of the benchmark are measured with the engine benchmark on its fixed machine, see [The run](benchmarks.md#the-run), and the section [The native paths and the Python bindings](benchmarks.md#the-native-paths-and-the-python-bindings) of the benchmark page reports them: per engine the native time, the time through the Python bindings and the overhead of the bindings, and every path relative to sbmlsim-core native, its tables and figures written from the committed measurement JSON by `python -m sbmlsim_compare report --native-page --native-figure`. The dashboard shows the overhead of every published run of the native benchmark (`Python ÷ native` of its timings).
