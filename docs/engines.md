# The engines

roadrunner, COPASI, AMICI and OpenCOR are the four engines of `sbmlsim-compare`. roadrunner, COPASI and AMICI moved here from sbmlsim 0.59.0, the last release where they are engines of its simulator next to the engine core, as they were: their models, their executors and the python scan path they run on, adapted only to build on the [stable API of sbmlsim](public-api.md). sbmlsim now simulates with the engine core alone (sbmlsim-core), so this package is where the engine core is compared with the others: on the [corpora](corpora.md) and in the [benchmark](benchmarks.md). OpenCOR was added later, see [OpenCOR](#opencor). The results of the engines of sbmlsim 0.59.0 are frozen as records, which the moved engines are compared with (see [The proof of the move](#the-proof-of-the-move)).

## What an engine runs

An engine runs plans. sbmlsim compiles a simulation or a scan against a model into its plans (`sbmlsim.simulator.plans.compile_scan`, the planner of sbmlsim-core), a plan per simulation and model with the values of the pre-initialization, the changes merged into one event per time, the steady states and the output times, every number in the units of the model. The executor of an engine runs a plan with the semantics of PEtab v2, so the engines simulate the same thing as the engine core: the state before and after a change at its time, the events a change fires, an event of the model as two rows in the steps of the integrator and the steady state of the same criterion. A difference between two engines is a difference of their integrators.

| Engine | Model | Executor | Integrator |
|---|---|---|---|
| `roadrunner` | `sbmlsim_compare.model.model_roadrunner.RoadrunnerSBMLModel` | `sbmlsim_compare.simulator.executor` | CVODE of libroadrunner |
| `copasi` | `sbmlsim_compare.model.model_copasi.CopasiSBMLModel` | `sbmlsim_compare.simulator.executor_copasi` | LSODA of COPASI |
| `amici` | `sbmlsim_compare.model.model_amici.AmiciSBMLModel` | `sbmlsim_compare.simulator.executor_amici` | CVODES of AMICI |
| `opencor` | `sbmlsim_compare.model.model_opencor.OpencorSBMLModel` | `sbmlsim_compare.simulator.executor_opencor` | CVODE of libOpenCOR, on the CellML sbml2cellml converts the SBML to |

The models of the engines share the base `sbmlsim_compare.model.model_engine.EngineModel`: it reads the SBML of a model once, flattens a hierarchical model, adds the parameters of its description and derives its symbols and units, and it declares the hooks an executor needs (`initialize`, `reset`, `value`, `set_selections`, `set_integrator_settings`, `integrator_state`, `state_ids`, ...). `load_model(model, engine)` is the one place a model of an engine is created; a model of one engine is loaded again in another one from its description. The module docstrings of the executors of COPASI and AMICI list their known differences to roadrunner.

COPASI imports a model without its annotations and without the package distrib (`model_copasi._importable`): the import of python-copasi 4.48 ended the process with a segmentation fault or a corrupted heap now and then for the same document when its elements carried annotations (5 of 12 imports of the model `hba1c` of pkdb_models, with the RDF of sbmlutils) and every time for the models of pkdb_models which enable distrib for the uncertainties and domains of their parameters. An annotation and an uncertainty describe a model and change no simulation, so COPASI simulates the same mathematics as the other engines; a model which still draws from a distribution in its math is refused with an `UnsupportedModelError`. The crash was not reproduced with a public model (the packaged models of sbmlsim, which carry annotations and distrib, and a minimal distrib document import every time), so it is not reported upstream yet.

python-copasi 4.49 changed how LSODA in COPASI handles a root function which is exactly 0 when an integration starts: 4.48.311 did not watch it until it left 0, which the executor relied on for a comparison of a trigger which COPASI found turned at its threshold, e.g. `G: X > 0` at `X = 0` with `t0=true`, whose event COPASI fires at the initial values; 4.49.312 finds it leaving 0 and fired the event a second time. The executor keeps such a comparison turned: after `resetEventsFound` its roots are toggled back to the turned state (`CopasiSBMLModel.reset_events_found`), except at the first start from the initial values when COPASI queued the event there and executes it itself, where COPASI keeps the states of their roots itself. Two defects of 4.49.312 the executor could not correct are fixed in **python-copasi 4.49.313, the floor of the extra `copasi`**, which keeps a trigger that toggled at a time from toggling again at that time (`CMathEvent::CTrigger::CRootProcessor::calculateTrueValue(const C_FLOAT64 & time)`, copasi/COPASI issue 3368): an event of the model which sets an operand of another trigger exactly to its threshold inside an integration (`E: X = 0` and `G: X > 0`) made COPASI fire `G` again and again at that time until LSODA exceeded its internal step limit, also without the executor (`tests/data/copasi_landing`, where 4.48.311 missed the crossing, which the executor fired), and a trigger of the time at a horizon of a steady state fired twice at the first start. Both are plain tests now, and the reproducer of the first one pins the fixed behaviour: COPASI integrates the model and fires `G` once, as roadrunner. The states of the roots of COPASI, which the executor reads to see a comparison it found turned and a crossing it missed, come from `CMathContainer::getRootProcessors` and `CRootProcessor::isTrue`; they were read out of the raw value array of the math container while that API was not known (copasi/basico#87), with the block of states located after the block of roots and validated by probes, which 4.49.313 no longer lets validate, since a root which toggled at the current time keeps its value. The steps of COPASI on a delayed event, which 4.48.311 failed (`TCRIT behind TCUR`), agree with roadrunner. One comparison the executor cannot shift off its threshold remains: a trigger whose threshold is exactly 0 and whose comparison is at it at the start, e.g. the `time > 0` of BIOMD0000000339. The executor leaves such a comparison alone when COPASI found it turned and fired its event itself, which it told from the state of the root; 4.49.313 leaves that state true whether or not the event fired, so the executor does not shift it, COPASI fires the event at the first output time instead of at the start and writes two rows there, and the entry is a `simulation_error` where 4.49.312 made it a `differs` (sbmlsim-compare#104).

An import of SBML adds the kinetic laws and function definitions of a model to the global function list of COPASI (`Function for reaction1`), which outlives the data model of the model. A later import of another model with a function of the same name got a renamed copy (`Function for reaction1_1`), which python-copasi 4.49 failed to compile now and then, so 14 cases of the SBML Test Suite were `not_read` or `pass` depending on the models their worker had run before them. A model which is closed or garbage collected therefore removes its data model and then the user defined functions which no data model uses any more (`purgeUnusedUserDefinedFunctions`, `model_copasi._remove_datamodel`); the functions of a model which is still open are kept. `tests/model/test_model_copasi.py` imports the cases which broke `00224` before it (`tests/data/copasi_functions`).

### Repeated Python calls

The Python timing covers `Simulator.simulate`, including plan lookup, integration and result handling. For repeated calls on the same loaded model, the four adapters use the same simulation key and cache size as sbmlsim-core's Python interface. Each call still runs the engine and reads the requested outputs. Changed simulation inputs produce a different key. Model-level changes, unhashable inputs and custom compilation bypass reuse.

A first call includes plan construction. The fixed-model benchmark warms each path before measuring it. Keep first-call corpus timings separate from warm timings when comparing engines.

## OpenCOR

OpenCOR is driven through [libOpenCOR](https://opencor.ws/libopencor/), the simulation library of OpenCOR (the package `libopencor` of PyPI, Apache-2.0, the version of every measurement in `engine.version`), and not through the OpenCOR application. libOpenCOR simulates CellML and not SBML, so the SBML of a model is converted to CellML first, with [sbml2cellml](https://github.com/matthiaskoenig/sbml2cellml) (the package `sbml2cellml` of PyPI, MIT, its version in the packages of every measurement). sbml2cellml is the maintained converter from SBML to CellML 2.0: it reads every level and version of SBML, converts its rules, reactions and unit definitions, is tested against the SBML Test Suite, BioModels and the Physiome Model Repository with libOpenCOR, and converts in Rust without libsbml and libcellml. The converter of the CellML community, `sbml2cellml` of Andrew Miller (A1kmm/sbml2cellml, Auckland Bioengineering Institute), is a prototype in Ruby of 2009 to 2010 which has not changed for six years and writes CellML 1.1, which libOpenCOR reads only in a permissive mode; the converters through the CellML API (e.g. the CellML export of Antimony) went with the API. Both packages are the extra `opencor`, which `dev` installs.

The load of a model is the conversion and the load of the CellML, both timed, so the conversion is part of the load time of OpenCOR and a step of its own in every measurement (`timings.convert` and `timings.instantiate`, beside `timings.load` which contains both; the benchmark has them as the columns `convert s` and `instantiate s`):

1. `convert`: sbml2cellml converts the SBML the engine loads (`EngineModel.engine_sbml`, flattened and with the parameters of the description of the model) with its Rust converter (`sbml2cellml.rust.convert_sbml_to_cellml`, the default engine of `sbml2cellml.convert_sbml2cellml`) into one CellML component `sbml`: every compartment, parameter and species a variable of its id (a species in concentration unless it has only substance units; one in a compartment which changes has its amount in a variable `<species>_amount`), every reaction a variable of its rate, the rules equations, the initial assignments evaluated to initial values. A model the converter refuses, e.g. a `delay` or a `factorial` of a formula, is `not_read` with the message of the converter.
2. `instantiate`: libOpenCOR reads the CellML from memory, analyses it into a SED-ML document of a uniform time course and instantiates it, which generates the code of the model and compiles it with its LLVM. An issue of libOpenCOR, e.g. a model which is not fully constrained, refuses the model (`not_read`).

OpenCOR skips SBML models with events before conversion because libOpenCOR does not apply the CellML resets produced by sbml2cellml. Corpus and benchmark runs keep an unsupported measurement with no timings. The native C++ path checks the exported SBML before running a replay.

libOpenCOR integrates with CVODE (BDF, Newton iteration, a dense linear solver) from an initial time with the values of every variable at equidistant output times, and sets the initial value of a state or the value of a constant of a run by a change of its SED-ML (`SedChangeAttribute`, the value as the shortest text which reads back as the same double). The executor (`sbmlsim_compare.simulator.executor_opencor`) runs a plan on the segments of the executors of COPASI and AMICI (`sbmlsim_compare.simulator.segments`): every segment between two changes continues from the states and constants the model holds, so a change is a restart of CVODE; the output times of a segment are cut into runs of equidistant times, so a grid is one run and a time off the grid starts a run of its own; the steps of the integrator, which libOpenCOR does not expose, are a grid of 100 intervals per segment; a presimulation integrates over horizons growing by a factor of ten until the rates of change vanish. A value before the initialization which an initial assignment reads, or of a compartment, converts the SBML with the values set once more (sbml2cellml evaluates the initial assignments when it converts), kept per model for the next plan of the same values, and this conversion belongs to the simulation; any other value is a change of the first run. The integrator takes `relative_tolerance`, `absolute_tolerance` (one scalar resolved in CellML state coordinates), `maximum_num_steps` (the steps towards one output time, 20000 as in the engine core unless set, where libOpenCOR has 500) and `maximum_time_step`.

A concentration tolerance is expressed per unit volume. An override by species ID and a relative magnitude scale are expressed in amounts. The adapter resolves the requested weights using the loaded reference volumes and magnitudes, then converts each weight to the actual solver state. A reaction-driven species can be a CellML concentration in a fixed compartment and an amount in a changing compartment. A species governed by a concentration rate rule can stay a concentration in both engines even as its compartment changes. The minimum of the resolved CellML weights is passed to CVODE because libOpenCOR accepts one scalar. Equal weights are represented exactly. Otherwise some states receive stricter absolute weights. OpenCOR measurements record the requested state targets, the applied scalar, whether the targets were uniform, and whether both solvers covered the same physical states with equivalent weights for each measured trajectory in `simulation.absolute_tolerances`. The dedicated Python and native benchmarks record the timed and agreement phases independently. Ordinary corpus runs compare the timed output itself, and PEtab identifies each experiment. Changes of weights are reported in call order. For a time-dependent algebraic model, sbml2cellml can add an auxiliary clock with derivative one. It receives the requested other-state tolerance and is recorded without a core counterpart. A conversion between different state coordinates across a continuously changing or nonpositive volume has no single fixed physical factor and is reported as unsupported.

libOpenCOR compiles the code of a model at `-O3` for the CPU it runs on (as `-march=native`), contracting a multiplication and an addition into a fused multiply-add where the CPU has one (`llvm.fmuladd`, as Clang with `-ffp-contract=on`). The package cannot change this, unlike the compilation of AMICI, which it compiles with `-ffp-contract=off`, so the numbers of OpenCOR may differ in their last bits between CPUs with and without fused multiply-adds; every runner and workstation of the baselines has them. The package compiles nothing of OpenCOR itself.

## How each engine is run

Every engine is driven through the calls its own documentation and examples use. The code below is what the executor of each engine does for one timecourse of `n` output times at a relative tolerance `rtol` and an absolute tolerance `atol`, with the loading, the settings and the integration in the order the package calls them; the executors add the plan around it (the pre-initialization, the changes at their times, the events and the steady states, see [What an engine runs](#what-an-engine-runs)), which is the same work for all of them. Read it beside [How fair is this benchmark?](benchmarks.md#how-fair-is-this-benchmark).

**sbmlsim-core** (`sbmlsim`, the reference). The model is compiled to WebAssembly once and every simulation is one request to the engine, which carries the values before the initialization, the changes, the output times and the settings of CVODE; the engine holds no state between requests.

```py
from sbmlsim.model import AbstractModel
from sbmlsim.simulation import Simulation
from sbmlsim.simulator import Simulator

model = AbstractModel(source=sbml)
simulator = Simulator(relative_tolerance=rtol, absolute_tolerance=atol)
result = simulator.simulate(model, Simulation(start=0, end=end, steps=n - 1))
```

**libroadrunner.** The SBML is loaded with the LLJIT backend, which compiles the model, and the integrator is CVODE with the settings named as roadrunner names them.

```py
import roadrunner

options = roadrunner.LoadSBMLOptions()
options.setLLVMBackend(roadrunner.LoadSBMLOptions.LLJIT)
r = roadrunner.RoadRunner(sbml, options)
r.selections = selections
r.integrator.setValue("relative_tolerance", rtol)
r.integrator.setValue("absolute_tolerance", atol)
r.integrator.setValue("maximum_num_steps", steps)
rows = r.simulate(
    times=times
)  # or r.simulate(start, end) for the steps of the integrator
```

**COPASI.** The SBML is imported into a data model, which compiles the model, and the time course task runs LSODA over the output times with a data handler for the selections. COPASI has one absolute tolerance for every state where roadrunner has one per state, so it is given the smallest of them times `COPASI_ATOL_FACTOR`: it never integrates more loosely than the others.

```py
import COPASI

dm = COPASI.CRootContainer.addDatamodel()
dm.importSBMLFromString(sbml)
task = dm.getTask("Time-Course")
task.setMethodType(COPASI.CTaskEnum.Method_deterministic)
method = task.getMethod()
method.getParameter("Relative Tolerance").setDblValue(rtol)
method.getParameter("Absolute Tolerance").setDblValue(atol)
method.getParameter("Max Internal Steps").setUIntValue(steps)
problem = task.getProblem()
problem.setValues(" ".join(repr(t) for t in times))
problem.setUseValues(True)
problem.setDuration(end - start)
handler = COPASI.CDataHandler()
for name in common_names:
    handler.addDuringName(COPASI.CRegisteredCommonName(name))
dm.addInterface(handler)
task.initializeRawWithOutputHandler(COPASI.CCopasiTask.OUTPUT_DURING, dm)
task.processRaw(False)  # the rows are handler.getDuringData()
```

**AMICI.** The SBML is imported and built into a Python extension once, cached and reused, and every simulation is a solver and a model handed to `run_simulation`. The model has no parameter of a sensitivity (an empty parameter list): AMICI keeps the sensitivities of every parameter of the list at every output time whether or not it computes them, the states times the parameters per output time, 18 MB per output time of the perfusion. `maximum_num_steps` is the steps towards one output time (20000 as in the engine core unless set), which the executor turns into AMICI's limit of the steps of the whole integration, that many steps per interval between two output times; AMICI's own default of 10000 steps for the whole integration stopped the perfusion at 8192 output times.

```py
import amici
from amici.sim.sundials import run_simulation

amici.SbmlImporter(sbml, from_file=False).sbml2amici(
    name,
    directory,
    observation_model=[],
    compute_conservation_laws=False,
    generate_sensitivity_code=False,
)
model = amici.import_model_module(name, directory).get_model()
model.set_parameter_list([])
model.set_timepoints(list(times))
solver = model.get_solver()
solver.set_relative_tolerance(rtol)
solver.set_absolute_tolerance(atol)
solver.set_max_steps(steps * (len(times) - 1))
rdata = run_simulation(model, solver)
```

**OpenCOR.** libOpenCOR reads CellML and not SBML, so the SBML is converted by [sbml2cellml](https://github.com/matthiaskoenig/sbml2cellml) first; the conversion is measured as its own phase (`convert`) and is no part of the integration. libOpenCOR then instantiates the document, which generates and compiles the code of the model with its own LLVM, and runs it.

```py
import libopencor as oc
from sbml2cellml import convert_sbml2cellml

cellml = convert_sbml2cellml(sbml)  # measured as `convert`, not as the simulation
file = oc.File(path)  # the CellML written for libOpenCOR
document = oc.SedDocument(file)
simulation = document.simulation
simulation.initial_time = start
simulation.output_start_time = start
simulation.output_end_time = end
simulation.number_of_steps = n - 1
simulation.ode_solver.relative_tolerance = rtol
simulation.ode_solver.absolute_tolerance = atol
instance = document.instantiate()  # measured as `instantiate`: it compiles the model
instance.run()
```

The native paths run the same calls through the C++ API of the engine instead of its Python bindings, see [Native benchmarks](native.md).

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
