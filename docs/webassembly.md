# WebAssembly benchmarks

sbmlsim-core runs in a browser. Its [npm package](https://www.npmjs.com/package/sbmlsim-core) carries the engine compiled to WebAssembly (`engine.wasm`: the Rust engine with CVODE and IDA of SUNDIALS and its own sparse direct solver), its math library (`mathlib.wasm`) and its compiler (`compiler.wasm`, which compiles the SBML of a model into `model.wasm` inside the page), with the JavaScript which drives them. The WebAssembly paths of the [native benchmark](native.md) measure the same tasks on that package as the Python path and the Rust path measure them, so the page of the [benchmark](benchmarks.md#sbmlsim-core-in-the-browser) puts sbmlsim-core in a browser beside sbmlsim-core in Python and in native Rust:

| engine | path | what runs | measurement |
| --- | --- | --- | --- |
| `core` | `wasm-chromium` | the npm release of sbmlsim-core in headless Chromium, in a dedicated worker of a page | `<out>/<corpus>/core/wasm-chromium/<model>.json` |
| `core` | `wasm-node` | the npm release of sbmlsim-core in Node | `<out>/<corpus>/core/wasm-node/<model>.json` |

## The release

The paths run the npm release of the version of sbmlsim-core whose Python bindings the Python path runs: sbmlsim-core publishes both from one tag, so the Python path, the Rust path (the crates of that tag, see [The builds](native.md#the-builds)) and the WebAssembly paths run one release. `sbmlsim_compare.native.npm` downloads the tarball of the release from the registry of npm, checks it against the integrity the registry gives it (the sha512 which npm and the provenance of the release record) and unpacks it into a cache per version (`~/.cache/sbmlsim-compare/npm`, `SBMLSIM_COMPARE_NPM_CACHE`). Bindings built from a commit of the repository (the benchmark on the [development heads](benchmarks.md#the-releases-and-the-development-heads)) have no release on npm, and a run of them measures no WebAssembly path.

## The run

```bash
# Playwright and Node come with the extra `wasm` (part of `dev`), the browser of the release of Playwright once
uv sync --extra dev
uv run --no-sync playwright install chromium
# the tasks, as for every path of the native benchmark
uv run --no-sync python -m sbmlsim_compare native tasks benchmark --out tasks
uv run --no-sync python -m sbmlsim_compare native python tasks --out results
# the WebAssembly paths
uv run --no-sync python -m sbmlsim_compare native wasm tasks --out results --runtime chromium
uv run --no-sync python -m sbmlsim_compare native wasm tasks --out results --runtime node
# the check of every path, the WebAssembly paths among them
uv run --no-sync python -m sbmlsim_compare native check results --tasks tasks \
    --paths python rust cpp wasm-chromium wasm-node
```

`scripts/benchmark/run.sh` runs both paths on the benchmark machine after the C++ paths, pinned to the CPUs of the run after a wait for a quiet machine of its own (`conditions-native-wasm.json`), see [The run](benchmarks.md#the-run).

## The harness

`native/wasm/harness.mjs` is the harness of both runtimes, plain ECMAScript without an API of Node or of a page, and measures a task as the [Rust path](native.md#the-paths) measures it:

- `compile`: the SBML of the task (`model.xml`) compiled by `compiler.wasm` into `model.wasm` and its description, with the options of the task (`optimize`, `jacobian` and the analytic parameter Jacobian), and the compilation of `model.wasm` by the WebAssembly engine of the host (`WebAssembly.compile`); once, the first compilation of the model in the process, as the Rust path compiles its C into a private empty cache;
- `instantiate`: a new instance of the compiled model with its engine (`runtime.instantiate` of the module and the description: the instances of `mathlib.wasm`, `model.wasm` and `engine.wasm` in a memory of their own, and the load of the description);
- `simulate`: the request of the timed simulation of the task (`simulations.timed.request`, the request the package sends to the engine for `Simulator.simulate`), its JSON text made once as a host which keeps a request sends it, the values copied out of the memory of the engine as `instance.simulate` gives them.

A round is the median of `repetitions` timed calls after `warmups` untimed ones and a phase the median of `rounds` rounds, the method of every path, with the numbers of the task (`measure`). The output of every simulation of the task is computed before the timed calls, with the counters of the solver after it (`simulation.core_stats`), so a request the engine fails on is not timed, and every timed call must give the bits of that output. A model the compiler refuses is `unsupported`. The harness hands every output to Python as the bytes of its doubles, so the measurement has every value exactly.

**Chromium.** `python -m sbmlsim_compare native wasm --runtime chromium` serves the harness, the package and the tasks from `127.0.0.1` and opens `native/wasm/page.html` in Chromium of [Playwright](https://playwright.dev/python/) in its new headless mode (the channel `chromium`: the browser itself without a window, not the separate headless shell). The page runs the harness in a dedicated worker (`worker.mjs`), where a page runs its simulations, since a simulation is one synchronous call. The server sends the headers which isolate the page from other origins (`Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Embedder-Policy: require-corp`), which make the clock of the page the finer one of the browser: Chromium coarsens `performance.now()` to 5 µs in a page isolated so and to 100 µs otherwise. The measurement records whether the page was isolated and the resolution of its clock, measured in the worker.

**Node.** `--runtime node` runs `native/wasm/node.mjs` on the same harness, in the Node of the package `nodejs-wheel-binaries` of the extra `wasm`, which the lock pins (`SBMLSIM_COMPARE_NODE` names another).

Both runtimes compile WebAssembly with V8: lazily, a function at its first call with the baseline compiler Liftoff, and a function which runs often again with the optimizing compiler TurboFan. The warm-ups and the rounds of a task are what a page which simulates a model again and again gets; the cold `compile` is the module before any of its functions ran.

## The stack

Every measurement of a WebAssembly path records what it ran on (`environment.wasm` of the [measurement](measurement.md)):

- the runtime: its name and version (`chromium` and the version of the browser, `node` and the version of Node), the version of V8, the user agent, the cores the runtime reports (`navigator.hardwareConcurrency`), whether the page was isolated from other origins and the resolution of its clock;
- for Chromium, that it ran in its sandbox (`sandbox`), and every shared library it loaded from `LD_LIBRARY_PATH` instead of the system (`libraries`: the file, its sha256 and its package, which a `packages.json` of the directory names), for a machine which lacks a library of the browser;
- the features of WebAssembly the runtime supports (`supported_features`, validated with the smallest module of each feature) and the ones the modules were built with (`modules.<module>.features`, the custom section `target_features` LLVM writes, e.g. `simd128` and `bulk-memory` of `engine.wasm`), with the sha256 of `engine.wasm`, `mathlib.wasm` and `compiler.wasm`;
- the package: its name, version and the integrity of its tarball;
- the compiled model: the sha256 and the size of `model.wasm`, the sha256 of its description and its states.

Chromium always runs in its sandbox: its renderer and its worker in namespaces of their own with seccomp-BPF, as a visitor's browser runs a page. A machine whose kernel refuses an unprivileged user the namespaces (Ubuntu 24.04 restricts them by AppArmor, `kernel.apparmor_restrict_unprivileged_userns`) cannot run the path, and the run fails rather than measure a browser without its sandbox.

The machine (the CPU, its cores, the CPUs of the process, its memory, the operating system and the kernel, the load) is recorded as for every path, and the [stack of the page of the benchmark](benchmarks.md#the-stack) and of the dashboard is written from all of it.

## The check

The WebAssembly paths run the engine of the native paths, compiled to WebAssembly, and the functions of the model compiled to WebAssembly by `compiler.wasm` instead of to C by the C compiler of the machine, with the math functions of `mathlib.wasm` (the `libm` of Rust) instead of the ones of the C library. They are another model backend of the engine core (`engine.model_backend` `wasm`), and the [check](native.md#the-equivalence-check) compares them with the Python path of the engine core as it compares two model backends: the selections and the output times identical, and the scaled criterion of the benchmark (the largest difference of a column over its largest magnitude in the reference at most 2.7e-7, a column which is zero in the reference within the absolute tolerance 1e-12) on the simulation `agreement`, at the tight tolerances. The agreement it writes into the measurement (`agreement.python`) records the largest differences, so the tables say where the values were equal bit for bit, which they are where the math functions of the two libraries round alike. The two runtimes run the same modules, so `wasm-node` is also compared with `wasm-chromium` on every simulation of the task bit for bit. A WebAssembly path which disagrees fails the check and enters no ratio of the page.

## In your own browser

The dashboard shows the times of the benchmark machine. A button which ran the tasks in the browser of a reader would not measure what these paths measure: the site is served without the headers which isolate a page from other origins (GitHub Pages cannot send them), so the clock of a reader's page is coarsened to 100 µs in Chromium and to a millisecond in other browsers, the order of one simulation of the smaller models, and a median of single calls on it is no measurement. The harness runs in any page served with those headers: serve `native/wasm`, the unpacked package and the tasks as `python -m sbmlsim_compare native wasm` does and open `page.html` in your browser.
