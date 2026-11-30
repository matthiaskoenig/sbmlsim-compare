# The engines

roadrunner, COPASI and AMICI are the three engines of `sbmlsim-compare`. They moved here from sbmlsim 0.59.0, where they are engines of its simulator next to the engine core, as they were: their models, their executors and the python scan path they run on, adapted only to build on the [public API of sbmlsim](public-api.md). The package runs on sbmlsim 0.59.0, which still carries its own copies of the three engines, so the moved ones are compared with them (see [The proof of the move](#the-proof-of-the-move)). sbmlsim is planned to simulate with the engine core alone; this package is then where the engine core is compared with the three others.

## What an engine runs

An engine runs plans. sbmlsim compiles a simulation or a scan against a model into its plans (`sbmlsim.simulator.plans.compile_scan`, the planner of sbmlsim-core), a plan per simulation and model with the values of the pre-initialization, the changes merged into one event per time, the steady states and the output times, every number in the units of the model. The executor of an engine runs a plan with the semantics of PEtab v2, so the three engines simulate the same thing as the engine core: the state before and after a change at its time, the events a change fires, an event of the model as two rows in the steps of the integrator and the steady state of the same criterion. A difference between two engines is a difference of their integrators.

| Engine | Model | Executor | Integrator |
|---|---|---|---|
| `roadrunner` | `sbmlsim_compare.model.model_roadrunner.RoadrunnerSBMLModel` | `sbmlsim_compare.simulator.executor` | CVODE of libroadrunner |
| `copasi` | `sbmlsim_compare.model.model_copasi.CopasiSBMLModel` | `sbmlsim_compare.simulator.executor_copasi` | LSODA of COPASI |
| `amici` | `sbmlsim_compare.model.model_amici.AmiciSBMLModel` | `sbmlsim_compare.simulator.executor_amici` | CVODES of AMICI |

The models of the three engines share the base `sbmlsim_compare.model.model_engine.EngineModel`: it reads the SBML of a model once, flattens a hierarchical model, adds the parameters of its description and derives its symbols and units, and it declares the hooks an executor needs (`initialize`, `reset`, `value`, `set_selections`, `set_integrator_settings`, `integrator_state`, `state_ids`, ...). `load_model(model, engine)` is the one place a model of an engine is created; a model of one engine is loaded again in another one from its description. The module docstrings of the executors of COPASI and AMICI list their known differences to roadrunner.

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

`tests/test_sbmlsim_equivalence.py` runs the same simulations and scans with sbmlsim 0.59.0's own `Simulator(engine="roadrunner")` and with this package, in the same process: on the four packaged models of sbmlsim and on a model with events, with changes, events at the changes and a steady state, serially and in a pool, and with a `Formula`, its reduction and a `PK` observable on the HCTZ model, the two give the same numbers to the last bit. COPASI is compared within its integration on a grid, and AMICI, which is deterministic, to the last bit as well. The engine tests of sbmlsim moved with the code and run against it.

## Settings of roadrunner

The optimization level of the compilation of a model of roadrunner is `JitOptimization` of `sbmlsim_compare.engine` (`O0` to `O3`, `O2` by default, the variable `SBMLSIM_JIT_OPTIMIZATION`), and a model of AMICI is compiled once into the cache `~/.cache/sbmlsim/amici` (the variable `SBMLSIM_AMICI_CACHE`), which the workers of a pool load from.
