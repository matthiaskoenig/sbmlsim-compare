# sbmlsim-compare

[![ci](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml) [![lint](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml) [![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](https://opensource.org/licenses/MIT)

`sbmlsim-compare` compares simulators of models in the [Systems Biology Markup Language](https://sbml.org) (SBML) in two things: the **numerical results** they compute and the **speed of their integration**. It runs the Rust engine [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through [sbmlsim](https://github.com/matthiaskoenig/sbmlsim) and natively, against [libroadrunner](https://libroadrunner.org), [COPASI](https://copasi.org) and [AMICI](https://github.com/AMICI-dev/AMICI), each through Python and, where it has one, through its native API.

[Open the dashboard](dashboard/){ .md-button .md-button--primary } [The agreement of the model packages](agreement/pkdb_models/index.md){ .md-button } [The benchmarks](benchmarks.md){ .md-button }

The [dashboard](dashboard/) compares the run times of the engines on every corpus first: the time of every model relative to a reference engine of your choice as a distribution per engine and path, and the time over the size of the models with the trend of every engine, for the simulation, for load + simulate, for compile + load + simulate and for the compilation and the load alone. Its second view is the agreement of the results of every engine with sbmlsim-core, and the [agreement reports](agreement/pkdb_models/index.md) and the [benchmarks](benchmarks.md) give both in depth.

Every engine runs the plans which sbmlsim compiles (the planner of sbmlsim-core), so every engine simulates exactly what sbmlsim specifies: the changes at given times, the events at the changes, the steady states and the rows of the output. A difference between two engines is then a difference of their integrators and not of how each of them reads a simulation, see [The engines](engines.md).

## A first comparison

```python
import numpy as np
from sbmlsim.resources import HCTZ_SBML
from sbmlsim.simulation import Dimension, Scan, Simulation

from sbmlsim_compare import run

# three oral doses of hydrochlorothiazide, followed for a day in minutes
simulation = Simulation(end=24 * 60, times=np.linspace(0, 24 * 60, 241).tolist())
scan = Scan(simulation, [Dimension("dose", values={"PODOSE_hctz": [10, 25, 50]}, at=0)])

roadrunner = run("roadrunner", HCTZ_SBML, scan)
copasi = run("copasi", HCTZ_SBML, scan)
difference = abs(copasi["Cve_hctz"] - roadrunner["Cve_hctz"]).max()
```

`run(engine, model, scan)` and `simulate(engine, model, simulation)` are the entry points, for the engines `roadrunner`, `copasi` (the extra `copasi`) and `amici` (the extra `amici`); a scan returns a `ScanResult` of sbmlsim, whose attribute `engine` names the engine, and a simulation a `TimecourseResult`. `DataSetsComparison` (`sbmlsim_compare.comparison.diff`) matches the columns of the results of several simulators and reports their differences above the tolerances.

## What is here

- [The dashboard](dashboard/) and [the published results](published-results.md): the results of every run of the corpora and of the benchmark on every engine and path, the comparison of their run times, their agreement and their time courses, kept on the branch `results`.
- [Installation](installation.md): the package, its extras, sbmlsim without engines and the builds of libroadrunner it runs on.
- [The engines](engines.md): roadrunner, COPASI and AMICI, their executors and the python scan path, which moved here from sbmlsim 0.59.0, OpenCOR on the CellML sbml2cellml converts the SBML to, and the engine core of sbmlsim they are compared with.
- [Corpora](corpora.md): the SBML Test Suite, the PEtab test suite and the PEtab benchmark collection on every engine, pinned to the commits sbmlsim pins, the curated entries of BioModels with a SED-ML time course and the complex models, with the baselines of every engine and the continuous runs.
- Agreement of the model packages: [pkdb_models](agreement/pkdb_models/index.md) and [sbmlsim](agreement/sbmlsim/index.md), every model on every engine compared with the engine core, the code verification a release of a model cites (`agreement/<package>/`, its data `agreement/<package>/agreement.json`).
- [Records before the switch](records.md): the evaluator which holds the results of sbmlsim, pkpdsim and pkdb_models on the engine core to the rules of their records of libroadrunner.
- [Measurements](measurement.md): the measurement JSON every corpus and benchmark writes, and its schema.
- [Benchmarks](benchmarks.md): the load, one simulation and the scans of four packaged models and one large model in every engine, measured from time to time on a fixed machine on the newest versions, with the agreement of the engines with the engine core and the native speed of every engine next to its Python bindings.
- [Native benchmarks](native.md): one simulation through Python and natively, the Rust crates of sbmlsim-core, the C++ API of libroadrunner and the generated C++ of AMICI, with the check that the paths of an engine simulated the same, bit for bit.
- [The public API of sbmlsim](public-api.md): the rule that this package builds on the stable names of sbmlsim only, and the list of the names it uses.
- [Development](development.md): the environment, the checks, the commands of a run and what the package holds.

## Disclaimer

This benchmark is run as fairly as we can, and it is not neutral: **sbmlsim-core is our own simulator and we improve it against these measurements**, so it is the engine this benchmark is optimised for. Every engine is given the same simulation and the same tolerances and is driven through the calls its own documentation uses ([How each engine is run](engines.md#how-each-engine-is-run)), but another setting may well be faster for another tool, and nobody tunes the other engines against this page the way we tune ours. [How fair is this benchmark?](benchmarks.md#how-fair-is-this-benchmark) says what we do about it and what we cannot promise; if an engine is driven in a way its authors would not recommend, please [open an issue](https://github.com/matthiaskoenig/sbmlsim-compare/issues).

## License

[MIT](https://github.com/matthiaskoenig/sbmlsim-compare/blob/develop/LICENSE) © 2026 [Matthias König](https://livermetabolism.com). The corpora, the models and the simulators it runs carry their own licenses, see [Corpora](corpora.md) and [The engines](engines.md).

## How to cite

If you use these results, cite the repository and the versions of the engines the run records (`engines.json` of a published run, shown under **Versions, corpora and machine** of the [dashboard](dashboard/)):

> König, M. (2026). *sbmlsim-compare: comparison and benchmarking of SBML simulators* [Computer software]. https://github.com/matthiaskoenig/sbmlsim-compare

and cite the simulators themselves, each as its own authors ask: [sbmlsim](https://github.com/matthiaskoenig/sbmlsim), [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), [libroadrunner](https://libroadrunner.org), [COPASI](https://copasi.org), [AMICI](https://github.com/AMICI-dev/AMICI) and [OpenCOR](https://opencor.ws).

## Funding

Matthias König is supported by the German Research Foundation (DFG) within the Research Unit Programme FOR 5151 "QuaLiPerF (Quantifying Liver Perfusion-Function Relationship in Complex Resection - A Systems Medicine Approach)" by grant number 436883643 and by grant number 465194077 (Priority Programme SPP 2311, Subproject SimLivA).

Matthias König was supported by the Federal Ministry of Education and Research (BMBF, Germany) within the research network Systems Medicine of the Liver (LiSyM, grant number 031L0054). Matthias König has received funding from the EOSCsecretariat.eu which has received funding from the European Union's Horizon Programme call H2020-INFRAEOSC-05-2018-2019, grant Agreement number 831644.

© 2026 Matthias König, [https://livermetabolism.com](https://livermetabolism.com)
