# Measurements

Every path of the package which simulates a model writes the same document, the measurement JSON `measurement/1`: the runners of the [corpora](corpora.md), the Python [benchmark](benchmarks.md) and, later, the native benchmarks of sbmlsim-core (Rust) and libroadrunner (C++). One document is one model of one corpus, simulated by one engine on one path. Its JSON Schema is [`src/sbmlsim_compare/resources/measurement-1.schema.json`](https://github.com/matthiaskoenig/sbmlsim-compare/blob/develop/src/sbmlsim_compare/resources/measurement-1.schema.json), which every document is validated against before it is written (`sbmlsim_compare.measurement.write`).

| field | what it is |
|---|---|
| `schema` | `measurement/1` |
| `created` | when it was measured, ISO 8601 |
| `corpus` | `name` and the pinned `version` of the corpus |
| `model` | its `id` in the corpus, its file (`source`, relative to the root of the corpus), the `sha256` of the file and the `tags` of the corpus |
| `simulation` | `kind` (`timecourse`, `petab`, `sedml`, `scan`), `start`, `end`, `steps` or `times`, the `points` of a scan, the `selections`, the `changes` as sbmlsim writes them, the `tolerances` of the integrator and the file of the corpus the simulation is read from (`reference`) |
| `engine` | `name` (`core`, `roadrunner`, `copasi`, `amici`) and `version`, the one of its distribution for the Python path |
| `path` | `python`, `rust` or `cpp` |
| `status` | `code` (`ok`, `unsupported` with the reason, `failed` with the message), `message` and the `outcome` in the words of the corpus, the value of its baseline |
| `timings` | the phases by name (`load`, `compile`, `instantiate`, `simulate`, `scan_serial`, `scan_parallel`, ...), each the `median` of its `rounds` in seconds with the time of every round, the timed `calls` of a round and the `warmups` before them |
| `agreement` | `core`: against the engine core on the same simulation (`null` for the core); `reference`: against the reference of the corpus. Each has `max_abs`, `max_rel`, the `worst` column, the values `compared`, the `criterion` and whether it `passed` |
| `values` | further numbers of the corpus, e.g. the log-likelihood of a PEtab problem and its reference, or the configuration of a benchmark |
| `environment` | `python`, the `machine` (system, release, architecture, processor, CPUs) and the version of every package (`packages`, `null` for one which is not installed) |

The criteria of an agreement:

- `scaled`, the agreement of two engines of sbmlsim's benchmark: over the values finite in both results, the difference of a column is its largest difference divided by the largest magnitude of the column in the reference (`max_rel`), a column which is zero everywhere in the reference enters the largest absolute difference instead (`max_abs`); it passes when `max_rel` is at most `relative`, 2.7e-7 by default, the agreement of the engines at atol 1e-12 and rtol 1e-10 on the packaged models of sbmlsim, and `max_abs` at most `absolute`, the absolute tolerance the simulations were integrated with (the absolute term of the rule of the records before the switch). A column of the reference the result lacks (`missing`) and a comparison of no value fail it.
- `pointwise`, the criterion of the SBML Test Suite: `|c - u| <= absolute + relative |c|` at every point.
- `petab`: the simulation of every measurement within `absolute + relative |c|` of the corpus, and the log-likelihood (and the `chi2` of a case of the test suite) within its tolerance.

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

`measurement.write(document, out)` validates a document and writes it into `<out>/<corpus>/<engine>/<path>/<model id>.json`, and `measurement.read(out)` reads every measurement of a directory back, which `python -m sbmlsim_compare report` summarizes.
