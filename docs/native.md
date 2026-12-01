# Native benchmarks

The engine core of sbmlsim is a set of Rust crates of [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), which sbmlsim drives through their Python bindings, and libroadrunner is a C++ library, which sbmlsim-compare drives through its Python bindings. The native benchmark measures the same simulation on three paths, so the difference of two paths is what the layer between them costs and the agreement of their outputs proves that they measured the same thing:

| path | engine | what runs | measurement |
| --- | --- | --- | --- |
| `python` | `core` | `Simulator.simulate` of sbmlsim, the path of the [Python benchmark](benchmarks.md) | `<out>/<corpus>/core/python/<model>.json` |
| `rust` | `core` | `sbmlsim-compare-native` of `native/rust`, on the crates of sbmlsim-core | `<out>/<corpus>/core/rust/<model>.json` |
| `cpp` | `roadrunner` | `sbmlsim-compare-cpp` of `native/cpp`, on the C++ API of libroadrunner | `<out>/<corpus>/roadrunner/cpp/<model>.json` |

Every path writes the [measurement JSON](measurement.md) `measurement/1`, with the task it measured (`task`) and the output of every simulation of the task (`outputs`).

## The run

```bash
# the tasks of a model set: benchmark (the five models of the Python benchmark),
# complex-models (the catalogue of the variants of pkdb_models) or biomodels
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --out tasks

# the Python path
uv run --no-sync python -m sbmlsim_compare native python tasks --out results

# the Rust path and the C++ path, built as below
native/rust/target/release/sbmlsim-compare-native --out results tasks
native/cpp/build/sbmlsim-compare-cpp --out results tasks

# the equivalence check, which writes the agreements into the measurements
uv run --no-sync python -m sbmlsim_compare native check results --tasks tasks --out results/native.md
```

The measurements of the native benchmark go into a directory of their own: the Python path writes the files the Python benchmark writes for the same model, and neither the page of the Python benchmark nor the baselines of the corpora read a measurement of the native benchmark. `python -m sbmlsim_compare report results` summarizes them with a row per engine and path, and `python -m sbmlsim_compare report agreement <package> results` shows an engine on a native path as a column of its own, e.g. `core (rust)` or `roadrunner (cpp)`.

## The tasks

A task is one simulation of one model, written by Python and read by both native paths, a directory `<corpus>/<model id>/` of `model.xml` and `task.json` (`nativetask/1`, `sbmlsim_compare.native.tasks`):

- `model.xml` is the SBML the engine compiles, the SBML of the model with the parameters sbmlsim adds (`SBMLModel.engine_sbml`), and `sbml.sha256` its sha256;
- `compile` are the options the Python path compiles with (`optimize`, `jacobian` and the analytic parameter Jacobian of `compile_sbml`);
- `measure` is how every phase is timed: `repetitions` timed calls after `warmups` untimed ones make a round, and the phase is the median of `rounds` rounds;
- `times`, `selections`, `preinit` and `states` are the output times, the selections, the values before the initialization and the states of the absolute tolerance vector, in its order;
- `simulations` has two simulations, the ones of the Python benchmark of a model: `timed`, at the settings of a run (the defaults of `Simulator`: rtol 1e-10 and the absolute tolerance `AbsoluteTolerance()` of sbmlsim), which every path times, and `agreement`, at atol 1e-12 and rtol 1e-10, where the engines agree. Each has the settings of the integrator (the relative tolerance, the absolute tolerance of every state as the engine core computes it, the steps and the step sizes) and the request of `simulation/1` which sbmlsim sends to the engine for it.

The request is the one sbmlsim builds for the plan of the simulation (`simulation_plan`, then `executor_core.request_of`, a name outside the stable API of sbmlsim, see [The public API of sbmlsim](public-api.md)). A task is only written when that request, simulated once more on the engine of the bindings, gives the output of `Simulator.simulate` bit for bit, so the request is the simulation the Python path runs; a model without a task is listed with its reason in `<corpus>/tasks.json`.

A task carries the sha256 of its content, the canonical JSON of every field but `sha256`, which includes the sha256 of its SBML, and every measurement records it. The Python path builds the task of its model again before it measures and refuses a task file of another sha256: a task written by another version of a package is written again, never measured as it is.

## The paths

**Python.** The phases of the Python path: `compile`, `compile_sbml` of the bindings with the options of the task; `instantiate`, the load of the compiled module into the runtime of sbmlsim; `load`, `load_model` in the engine core, which finds the model compiled (the `load s` of the Python benchmark); and `simulate`, `Simulator.simulate` of the timed simulation, the whole path of sbmlsim: the plan, the request, the simulation on the engine and the result.

**Rust.** `sbmlsim-compare-native` runs the engine path of the bindings, call for call: `sbmlsim_compiler::compile` with the options of the task (`compile`), `Runtime::load` into the runtime of the embedded engine without a deadline and with the persistent cache of wasmtime, as `sbmlsim.model.model_core.runtime` creates it (`instantiate`), one instance of the native engine (`LoadedModel::instantiate_native`), on which the request of the timed simulation is simulated (`simulate`); `runtime` is the creation of the runtime, once per process. It links mimalloc as its global allocator, as the bindings do on every platform but macOS, since the compiler and the load allocate on their hot path. The difference of the Python path and the Rust path of a phase is therefore the Python layer: the bindings for `compile` and `instantiate`, sbmlsim for `simulate`.

**C++.** `sbmlsim-compare-cpp` loads `model.xml` with LLJIT at its default optimization level, as the Python path of roadrunner in sbmlsim-compare loads a model, the first load of the process (`first_compile`, which compiles the model) and the loads after it (`load`, which find it compiled in the cache of roadrunner); it sets the values before the initialization as initial values (`init(...)`), gives CVODE the settings of the simulation (the relative tolerance, the absolute tolerance of every state of roadrunner by its id in `states`, the steps, the step sizes, stiff), and a simulation is a reset of the model to its initial values and one `simulate` of the output times of the task (`simulate`). A request with changes or a steady state is not simulated: its measurement is `unsupported`, since the harness simulates time courses, and the check does not compare it.

Every phase of every path is measured the same way, a round being the median of its timed calls and the phase the median of the rounds, the method of the Python benchmark (`docs/benchmarks.md` of sbmlsim, `Measurement(median, rounds)`).

## The equivalence check

`python -m sbmlsim_compare native check <measurements> --tasks <tasks>` groups the measurements by corpus and model. The Python path of the engine core is the reference; for every model and path:

- the measurement exists (`missing` otherwise) and records the sha256 of the task file, whose content and SBML are checked;
- its output has the columns of the reference, i.e. the same selections, and the same output times;
- the Rust path agrees with the Python path by the native rule on every simulation: every value bit for bit equal where both ran on glibc, and within a relative 1e-7 of the reference elsewhere, the rule of the tests of sbmlsim-core, whose native engine takes `pow` of the C library;
- the C++ path agrees with the Python path of the engine core by the scaled criterion of the Python benchmark on the simulation `agreement` (the largest difference of a column over its largest magnitude in the core at most 2.7e-7, a column which is zero in the core within the absolute tolerance 1e-12, see [Measurements](measurement.md)).

The Rust path must have the status of the Python path; the C++ path of a model the reference did not simulate, or which the harness does not simulate, is `not_compared`. When the Rust path ran another build of the engine than the bindings of the Python path, i.e. the weekly run on the head of `develop` of sbmlsim-core, it is compared as another engine is, by the scaled criterion, and its row says so. A difference is a finding and fails the check (exit code 1), and so does a run in which nothing was compared; it never becomes a baseline. The table of the check has a row per model and path with the agreement and the medians of the phases, and its last line is the median ratio of the timed simulation of the Python path over the one of the Rust path.

## The builds

**Rust.** `native/rust` is a Cargo package on the crates `sbmlsim-abi`, `sbmlsim-compiler` and `sbmlsim-host` (with the feature `native`) of sbmlsim-core, pinned by the tag of the release whose bindings the Python path runs (`uv.lock`), v0.51.1, with the toolchain of sbmlsim-core (`rust-toolchain.toml`). The build of `sbmlsim-host` builds the engine for `wasm32-wasip1`, which needs the [wasi-sdk](https://github.com/WebAssembly/wasi-sdk) (34.0, as sbmlsim-core's continuous integration), in `native/rust/target/wasm-build`:

```bash
export WASI_SDK_PATH=$HOME/tools/wasi-sdk-34.0-x86_64-linux
cargo build --release --manifest-path native/rust/Cargo.toml
cargo test --release --manifest-path native/rust/Cargo.toml
# the head of develop of sbmlsim-core, as the weekly run builds it
native/rust/pin.sh develop
```

The binary records in every measurement the version of the crates with the commit cargo locked (`engine.version`, e.g. `0.51.1 (git 5ddd0c6d)`, and `environment.sources["sbmlsim-core"]` with the requested tag or branch) and the commit of sbmlsim-compare it was built from, with whether the checkout had changes (`build.rs`).

**C++.** The wheels of libroadrunner on the index of the builds of `develop` carry the Python module only, no headers and no shared library, so the C++ path builds libroadrunner from source: `native/cpp/build_roadrunner.sh` clones [sys-bio/roadrunner](https://github.com/sys-bio/roadrunner) at a pinned commit and runs its own build script (`scripts/build_roadrunner.sh`) against the prebuilt dependencies and LLVM its continuous integration uses, into `~/.cache/sbmlsim-compare/roadrunner/<commit>` (about 1 GB, a few minutes on 20 cores). The pinned commit is f35126ec, the build 2.12.0.dev742 of the wheel the Python path of roadrunner runs (`uv.lock`), so the C++ path and the Python path of roadrunner simulate with the same roadrunner; `-c develop` builds the head of the branch, as the weekly run does. The harness reads and writes JSON with [nlohmann/json](https://github.com/nlohmann/json) 3.12.0, pinned by its sha256:

```bash
native/cpp/build_roadrunner.sh
W=~/.cache/sbmlsim-compare/roadrunner/f35126ec5e8b94828d710af1e82e04895d29c761
cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
    -DROADRUNNER_INSTALL_PREFIX=$W/install -DLLVM_INSTALL_PREFIX=$W/llvm
cmake --build native/cpp/build
```

Every measurement of the C++ path records the version of libroadrunner with its commit (`engine.version`, e.g. `2.12.0 (git f35126ec)`) and the requested revision, which `build_roadrunner.sh` writes next to the install, and the commit of sbmlsim-compare the harness was configured from.

## Continuous integration

A pull request builds the Rust path (its target cached), runs its tests and runs the models of the benchmark but the large one through the Python and the Rust path, with the equivalence check of the two. The weekly run of the corpora (`corpora.yml`, also on demand) builds both native paths on the newest versions, the Rust path on the head of `develop` of sbmlsim-core and libroadrunner at the head of its `develop` branch (cached per commit), and runs the benchmark, the complex models and BioModels through the three paths and the check.

## A first measurement

Provisional: one run of the five models of the benchmark on 2026-12-01, on an interactive desktop which was not idle (a load average of 2 to 4 on 20 hardware threads, unpinned), a 12th Gen Intel Core i7-12700 with Ubuntu 24.04 and the kernel 7.0.0-44, sbmlsim-core 0.51.1 (bindings and crates) and libroadrunner 2.12.0 at f35126ec. The seconds are medians; the measurement of an idle machine for the documentation comes with the release 0.1.0 of the package.

| model | path | compile s | instantiate s | load s | simulate s |
| --- | --- | --- | --- | --- | --- |
| repressilator | python | 0.000647 | 0.000106 | 0.0118 | 0.000586 |
| repressilator | rust | 0.00068 | 5.48e-05 | - | 0.000446 |
| repressilator | cpp | - | - | 0.00276 | 0.000591 |
| demo | python | 0.00111 | 0.000114 | 0.0141 | 0.000168 |
| demo | rust | 0.0011 | 5.37e-05 | - | 1.44e-05 |
| demo | cpp | - | - | 0.00247 | 0.00013 |
| midazolam | python | 0.0052 | 0.000493 | 0.00635 | 0.000664 |
| midazolam | rust | 0.00524 | 0.000169 | - | 0.000376 |
| midazolam | cpp | - | - | 0.00636 | 0.000783 |
| hctz | python | 0.0051 | 0.000398 | 0.00839 | 0.000859 |
| hctz | rust | 0.00511 | 0.000157 | - | 0.000656 |
| hctz | cpp | - | - | 0.0123 | 0.00108 |
| perfusion | python | 0.223 | 0.0065 | 0.126 | 0.0515 |
| perfusion | rust | 0.232 | 0.00336 | - | 0.0524 |
| perfusion | cpp | - | - | 0.169 | 0.0724 |

The compilation costs the same on both paths of the engine core, as it should for one call of the same compiler. The Python layer is the instantiation (the bindings convert the description of the model) and, for a simulation of a small model, sbmlsim around one request: 0.15 ms of the 0.17 ms of the demo model, about 0.2 ms of HCTZ, nothing which a simulation of the large model shows. The Rust path agrees with the Python path bit for bit on every model; the C++ path agrees with the engine core within the criterion on four models and differs on the large one (7.49e-6 in `BUF_out`), the difference the Python benchmark reports for roadrunner on that model, which is therefore one of the engines and not of a path.
