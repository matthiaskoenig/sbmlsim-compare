# Measurements

Every path of the package which simulates a model writes the same document, the measurement JSON `measurement/1`: the runners of the [corpora](corpora.md), the Python [benchmark](benchmarks.md) and the [native benchmarks](native.md) of sbmlsim-core (Rust), libroadrunner (C++), AMICI (C++), OpenCOR (C++) and COPASI (C++). One document is one model of one corpus, simulated by one engine on one path. Its JSON Schema is [`src/sbmlsim_compare/resources/measurement-1.schema.json`](https://github.com/matthiaskoenig/sbmlsim-compare/blob/develop/src/sbmlsim_compare/resources/measurement-1.schema.json), which every document is validated against before it is written (`sbmlsim_compare.measurement.write`).

| field | what it is |
|---|---|
| `schema` | `measurement/1` |
| `created` | when it was measured, ISO 8601 |
| `corpus` | `name` and the pinned `version` of the corpus |
| `model` | its `id` in the corpus, its file (`source`, relative to the root of the corpus), the `sha256` of the file, the `tags` of the corpus and the `size` of its SBML model (`measurement.model_size`: its `species`, global `parameters`, `compartments`, `reactions` and `events`, a hierarchical model flattened), which the Python paths record and the dashboard plots the timings over |
| `simulation` | `kind` (`timecourse` or `sedml`; an archived measurement may carry `petab` or `scan`, which the package measures no longer), `start`, `end`, `steps` or `times`, the `selections`, the `changes` of the simulation, the `tolerances` of the integrator and the file of the corpus the simulation is read from (`reference`) |
| `engine` | `name` (`core`, `roadrunner`, `copasi`, `amici`, `opencor`), `version`, the one of its distribution for the Python path, for the engine core the `model_backend` which ran the model (`native-c`, the native C model, or `native-jit`, the JIT of sbmlsim-core, which compiles the same functions in the process) and the `integrator_backend`, and the `options` it compiled the model with, e.g. the optimization level of the JIT of roadrunner (`jit_optimization`) and the sha256 of the static library of a model of AMICI (`model_library`) of the native benchmark |
| `path` | `python`, `rust` or `cpp`, how the engine was driven; a measurement of the JIT of the engine core is a row of its own, its path followed by `-jit` (`measurement.row_path`: `python-jit`, `rust-jit`), in its file and in every table, figure and published result |
| `status` | `code` (`ok`, `unsupported` with the reason, `failed` with the message), `message` and the `outcome` in the words of the corpus, the value of its baseline |
| `timings` | the phases by name (`load`, `compile`, `instantiate`, `simulate`, ...), each the `median` of its `rounds` in seconds with the time of every round, the timed `calls` of a round and the `warmups` before them |
| `agreement` | `core`: against the engine core on the same simulation (`null` for the core where the reference is the core at the tolerances of the simulation; in the corpora of time courses the reference is the core at tighter tolerances, `reference_tolerances`, and the agreement of the core is its own integration error, see [The reference of a time course](corpora.md#the-reference-of-a-time-course)); `python`: a native path against the Python path of its own engine on the same task (the [native benchmark](native.md)); `reference`: against the reference of the corpus. Each has `max_abs`, `max_rel`, the `worst` column, the values `compared`, the `criterion` and whether it `passed`, and a failed agreement which its baseline lists as unstable the reason, `unstable` (the [native benchmark](native.md)). An agreement with the core at tighter tolerances also has the integration error of the core over its bound (`reference_error`), the difference of the result beyond its bound in units of that error (`error_multiple`) and whether the error explains the difference (`sensitive`) |
| `values` | further numbers of the corpus, e.g. the configuration of a benchmark |
| `task` | the task of the [native benchmark](native.md) the measurement simulated: its `file` in the directory of the tasks and its `sha256`, which the paths of one model share |
| `outputs` | the output of every simulation of a task by its name (`timed`, `agreement`): the `columns`, `time` first, and the rows, every value the shortest decimal which reads back as its double and a value which is not finite by its name (`NaN`, `Infinity`, `-Infinity`), so two paths are compared bit for bit; a corpus run with `--timecourses` records the time course of every simulation as `timecourse`, the columns of the [dashboard](published-results.md) (the ones of the largest differences first, 12 at most) thinned to the rows which are visibly apart, which the published results show |
| `environment` | `python` (`null` for a native path, which runs no python), the `machine` (system, release, architecture, processor, CPUs, the C library, `libc`, the `runner`: `github-hosted`, `github-self-hosted` or `local`, and the `cpu`: vendor, model name and its vector extensions, e.g. `avx2`, `avx512f`, which a library may pick its kernels by, recorded by the Python, Rust and C++ paths alike, which a native path does not record) and the version of every package (`packages`, `null` for one which is not installed), with where a package not installed from an index was installed from (`sources`: the commit of a repository, of the crates of sbmlsim-core of the Rust path and of libroadrunner of the C++ path) |

The criteria of an agreement:

- `mixed`, the agreement of two engines: over the values finite in both results, a column agrees when its largest difference is at most `relative` (2.7e-7, the agreement of the engines at atol 1e-12 and rtol 1e-10 on the packaged models) times its largest magnitude in the reference plus `absolute`, the absolute tolerance the simulations were integrated with, the form of the criterion of the SBML Test Suite with the magnitude of the column in place of the value of a point. `ratio` is the largest difference of a column over that bound and the agreement passes when it is at most 1; `max_rel` and `max_abs` are measured as for `scaled` and reported beside it. A column whose magnitude is near the absolute tolerance, e.g. the flux of a fast reaction near its equilibrium, a difference of two nearly equal terms (the bicarbonate buffer of the perfusion of the benchmark at about 1e-9), is so judged by the accuracy the engines integrate it with and not by a relative difference neither engine can reach: roadrunner and OpenCOR differ from the core there by 4e-14 to 7e-14, a relative 1e-5 of the column. A column of the reference the result lacks (`missing`) and a comparison of no value fail it.
- `scaled`, the criterion of two engines before `mixed`, which archived measurements carry and are judged by: over the values finite in both results, the difference of a column is its largest difference divided by the largest magnitude of the column in the reference (`max_rel`), a column which is zero everywhere in the reference enters the largest absolute difference instead (`max_abs`); it passes when `max_rel` is at most `relative`, 2.7e-7 by default, the agreement of the engines at atol 1e-12 and rtol 1e-10 on the packaged models, and `max_abs` at most `absolute`, the absolute tolerance the simulations were integrated with. A column of the reference the result lacks (`missing`) and a comparison of no value fail it.
- `pointwise`, the criterion of the SBML Test Suite: `|c - u| <= absolute + relative |c|` at every point.
- `petab`: the criterion of the PEtab corpora of archived measurements, which the package runs no longer.
- `native`: two paths of one engine on the same simulation, a native path of the native benchmark against the Python path of its engine (the Rust path, another build of the engine core, against the bindings; the C++ path, the C++ API of the build of libroadrunner the wheel was built from, against roadrunner in Python): every value bit for bit equal where both ran on glibc (`relative` 0) and within `relative` 1e-7 of the reference elsewhere, every column and row of the reference compared.

```python
import numpy as np

from sbmlsim_compare import measurement

document = measurement.measurement(
    corpus="example",
    corpus_version="1",
    model_id="decay",
    source="decay.xml",
    sha256=None,
    simulation={"kind": "timecourse", "start": 0.0, "end": 10.0, "steps": 10},
    engine="roadrunner",
    status=measurement.status(measurement.OK, outcome="pass"),
    timings={
        "simulate": measurement.timing([1.2e-3, 1.1e-3, 1.3e-3], calls=20, warmups=3)
    },
    agreement_core=measurement.scaled_agreement(
        {"x": np.array([1.0, 0.5, 0.25])},
        {"x": np.array([1.0, 0.5, 0.2500001])},
        absolute=1e-12,
    ),
)
measurement.validate(document)
print(document["agreement"]["core"]["max_rel"], document["agreement"]["core"]["passed"])
```

`measurement.write(document, out)` validates a document and writes it into `<out>/<corpus>/<engine>/<row>/<model id>.json`, its row the path of `measurement.row_path`, and `measurement.read(out)` reads every measurement of a directory back, which `python -m sbmlsim_compare report` summarizes.
