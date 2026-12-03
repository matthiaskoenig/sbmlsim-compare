# sbmlsim-compare

[![ci](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/ci.yml) [![lint](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml/badge.svg)](https://github.com/matthiaskoenig/sbmlsim-compare/actions/workflows/lint.yml) [![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](https://opensource.org/licenses/MIT)

`sbmlsim-compare` compares and benchmarks simulators of models in the [Systems Biology Markup Language](https://sbml.org) (SBML): the Rust engine [sbmlsim-core](https://github.com/matthiaskoenig/sbmlsim-core), through [sbmlsim](https://github.com/matthiaskoenig/sbmlsim), against [libroadrunner](https://libroadrunner.org), [COPASI](https://copasi.org) and [AMICI](https://github.com/AMICI-dev/AMICI).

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

- [Installation](installation.md): the package, its extras, sbmlsim without engines and the builds of libroadrunner it runs on.
- [The engines](engines.md): roadrunner, COPASI and AMICI, their executors and the python scan path, which moved here from sbmlsim 0.59.0, and the engine core of sbmlsim they are compared with.
- [Corpora](corpora.md): the SBML Test Suite, the PEtab test suite and the PEtab benchmark collection on every engine, pinned to the commits sbmlsim pins, the curated entries of BioModels with a SED-ML time course and the complex models, with the baselines of every engine and the continuous runs.
- Agreement of the model packages: [pkdb_models](agreement/pkdb_models/index.md) and [sbmlsim](agreement/sbmlsim/index.md), every model on every engine compared with the engine core, the code verification a release of a model cites (`agreement/<package>/`, its data `agreement/<package>/agreement.json`).
- [Records before the switch](records.md): the evaluator which holds the results of sbmlsim, pkpdsim and pkdb_models on the engine core to the rules of their records of libroadrunner.
- [Measurements](measurement.md): the measurement JSON every corpus and benchmark writes, and its schema.
- [Benchmarks](benchmarks.md): the load, one simulation and the scans of four packaged models and one large model in every engine, measured weekly on a fixed machine on the newest versions, with the agreement of the engines with the engine core and the native speed of every engine next to its Python bindings.
- [Native benchmarks](native.md): one simulation through Python and natively, the Rust crates of sbmlsim-core, the C++ API of libroadrunner and the generated C++ of AMICI, with the check that the paths of an engine simulated the same, bit for bit.
- [The dashboard](dashboard/) and [the published results](published-results.md): the results of every scheduled run of the corpora on every engine and path, their agreement, timings and time courses, kept on the branch `results`.
- [The public API of sbmlsim](public-api.md): the rule that this package builds on the stable names of sbmlsim only, and the list of the names it uses.
