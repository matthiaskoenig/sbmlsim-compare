# The engines

roadrunner, COPASI and AMICI are the three engines of `sbmlsim-compare`. They moved here from sbmlsim 0.59.0, the last release where they are engines of its simulator next to the engine core, as they were: their models, their executors and the python scan path they run on, adapted only to build on the [stable API of sbmlsim](public-api.md). sbmlsim now simulates with the engine core alone (sbmlsim-core), so this package is where the engine core is compared with the three others: on the [corpora](corpora.md) and in the [benchmark](benchmarks.md). The results of the engines of sbmlsim 0.59.0 are frozen as records, which the moved engines are compared with (see [The proof of the move](#the-proof-of-the-move)).

## What an engine runs

An engine runs plans. sbmlsim compiles a simulation or a scan against a model into its plans (`sbmlsim.simulator.plans.compile_scan`, the planner of sbmlsim-core), a plan per simulation and model with the values of the pre-initialization, the changes merged into one event per time, the steady states and the output times, every number in the units of the model. The executor of an engine runs a plan with the semantics of PEtab v2, so the three engines simulate the same thing as the engine core: the state before and after a change at its time, the events a change fires, an event of the model as two rows in the steps of the integrator and the steady state of the same criterion. A difference between two engines is a difference of their integrators.

| Engine | Model | Executor | Integrator |
|---|---|---|---|
| `roadrunner` | `sbmlsim_compare.model.model_roadrunner.RoadrunnerSBMLModel` | `sbmlsim_compare.simulator.executor` | CVODE of libroadrunner |
| `copasi` | `sbmlsim_compare.model.model_copasi.CopasiSBMLModel` | `sbmlsim_compare.simulator.executor_copasi` | LSODA of COPASI |
| `amici` | `sbmlsim_compare.model.model_amici.AmiciSBMLModel` | `sbmlsim_compare.simulator.executor_amici` | CVODES of AMICI |

The models of the three engines share the base `sbmlsim_compare.model.model_engine.EngineModel`: it reads the SBML of a model once, flattens a hierarchical model, adds the parameters of its description and derives its symbols and units, and it declares the hooks an executor needs (`initialize`, `reset`, `value`, `set_selections`, `set_integrator_settings`, `integrator_state`, `state_ids`, ...). `load_model(model, engine)` is the one place a model of an engine is created; a model of one engine is loaded again in another one from its description. The module docstrings of the executors of COPASI and AMICI list their known differences to roadrunner.

COPASI imports a model without its annotations and without the package distrib (`model_copasi._importable`): the import of python-copasi 4.48 ended the process with a segmentation fault or a corrupted heap now and then for the same document when its elements carried annotations (5 of 12 imports of the model `hba1c` of pkdb_models, with the RDF of sbmlutils) and every time for the models of pkdb_models which enable distrib for the uncertainties and domains of their parameters. An annotation and an uncertainty describe a model and change no simulation, so COPASI simulates the same mathematics as the other engines; a model which still draws from a distribution in its math is refused with an `UnsupportedModelError`. The crash was not reproduced with a public model (the packaged models of sbmlsim, which carry annotations and distrib, and a minimal distrib document import every time), so it is not reported upstream yet.

python-copasi 4.49.312, the floor of the extra `copasi`, changed how LSODA in COPASI handles a root function which is exactly 0 when an integration starts: 4.48.311 did not watch it until it left 0, which the executor relied on for a comparison of a trigger which COPASI found turned at its threshold, e.g. `G: X > 0` at `X = 0` with `t0=true`, whose event COPASI fires at the initial values; 4.49.312 finds it leaving 0 and fired the event a second time. The executor keeps such a comparison turned: after `resetEventsFound` its roots are toggled back to the turned state (`CopasiSBMLModel.reset_events_found`), except at the first start from the initial values when COPASI queued the event there and executes it itself: a toggle there makes COPASI give an output row of its own (BIOMD0000000339, `time > 0` at 0), so such an event still fires a second time, e.g. a trigger of the time at a horizon of a steady state (2 tests, strict expected failures, `tests.engines.COPASI_449_FIRST_START`), and BIOMD0000000339 stays `differs`. One case it cannot correct either: an event of the model which sets an operand of another trigger exactly to its threshold inside an integration of COPASI (`E: X = 0` and `G: X > 0`) makes COPASI 4.49 fire `G` again and again at that time until LSODA exceeds its internal step limit, also without the executor (`tests/data/copasi_landing`, where 4.48.311 missed the crossing, which the executor fired). Its 12 tests are strict expected failures (`tests.engines.COPASI_449_LANDING`); the steps of COPASI on a delayed event, which 4.48.311 failed (`TCRIT behind TCUR`), now agree with roadrunner.

An import of SBML adds the kinetic laws and function definitions of a model to the global function list of COPASI (`Function for reaction1`), which outlives the data model of the model. A later import of another model with a function of the same name got a renamed copy (`Function for reaction1_1`), which python-copasi 4.49 failed to compile now and then, so 14 cases of the SBML Test Suite were `not_read` or `pass` depending on the models their worker had run before them. A model which is closed or garbage collected therefore removes its data model and then the user defined functions which no data model uses any more (`purgeUnusedUserDefinedFunctions`, `model_copasi._remove_datamodel`); the functions of a model which is still open are kept. `tests/model/test_model_copasi.py` imports the cases which broke `00224` before it (`tests/data/copasi_functions`).

## Simulations and scans

`sbmlsim_compare.runner` has the two entry points:

```python
from sbmlsim.resources import REPRESSILATOR_SBML
from sbmlsim.simulation import Change, Dimension, Scan, Simulation

from sbmlsim_compare.runner import run, simulate

simulation = Simulation(end=100, changes=[Change(50, {"PX": 10})])
timecourse = simulate("roadrunner", REPRESSILATOR_SBML, simulation)

scan = Scan(simulation, [Dimension("hill", values={"n": [1.8, 2.0, 2.2]})])
result = run("roadrunner", REPRESSILATOR_SBML, scan, n_workers=2)
```

Both build a `sbmlsim_compare.simulator.Simulator` of the engine and the settings of the integrator, by their names in roadrunner (`relative_tolerance`, `absolute_tolerance`, `maximum_num_steps`, ...). A scan runs its points in chunks of one plan, serially or in a pool of `sbmlsim.parallel`, a worker loading the model once in the engine of the model of the parent; its result does not depend on the number of workers, bitwise with roadrunner and AMICI and within the integration with COPASI, whose results are not bitwise reproducible across loads of a model. The observables of sbmlsim (`Formula`, `PK`, `Custom`) are evaluated on the native solution of every point (`sbmlsim_compare.simulator.observables`).

## The proof of the move

The simulations and scans of `tests/equivalence_cases.py` were run with sbmlsim 0.59.0's own `Simulator(engine=...)` of roadrunner, COPASI and AMICI and frozen as records in `tests/data/sbmlsim_0_59` (`scripts/record_equivalence.py`, the versions in its `manifest.json`: sbmlsim 0.59.0, libroadrunner 2.12.0.dev742, python-copasi 4.48.311, AMICI 1.2.0). `tests/test_sbmlsim_equivalence.py` runs them with this package on the sbmlsim without engines and compares them with the records: on the four packaged models of sbmlsim and on a model with events, with changes, events at the changes and a steady state, serially and in a pool, and with a `Formula`, its reduction and a `PK` observable on the HCTZ model, roadrunner gives the same numbers to the last bit. COPASI is compared within its integration on a grid, and AMICI, which is deterministic, to the last bit on every machine. AMICI is compiled from source on the machine it runs on, its library at the installation (`tool.uv.extra-build-variables` of `pyproject.toml`) and every model when it is loaded first (`model_amici.COMPILE_FLAGS`), both with `-ffp-contract=off`: the gcc of a hosted runner of GitHub (Ubuntu 26.04 with the architecture variant `amd64v3`) targets x86-64-v3 and contracts a multiplication and an addition into a fused multiply-add by default, which moved the scan of the case `events` by up to 7e-10 relative from its record, written on a machine whose compiler targets x86-64. The engine tests of sbmlsim moved with the code and run against it.

## Settings of roadrunner

The optimization level of the compilation of a model of roadrunner is `JitOptimization` of `sbmlsim_compare.engine` (`O0` to `O3`, `O2` by default, the variable `SBMLSIM_JIT_OPTIMIZATION`), and a model of AMICI is compiled once into the cache `~/.cache/sbmlsim/amici` (the variable `SBMLSIM_AMICI_CACHE`), which the workers of a pool load from.
