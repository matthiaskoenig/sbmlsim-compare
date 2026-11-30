# The public API of sbmlsim

`sbmlsim-compare` builds on sbmlsim and on public names of it only, so sbmlsim can change its internals without breaking this package: the simulations, scans and observables, the planner which compiles them into plans (`compile_scan`, `Plan`), the results (`ScanResult`, `TimecourseResult`), the symbols and units of a model and the units registry, the pools of `sbmlsim.parallel` and a few helpers.

## The rule

No import of the package, the tests, the examples and the scripts names a private name of sbmlsim, i.e. a module or a name with a leading underscore (dunders such as `__version__` excepted). `tests/test_sbmlsim_api.py` checks it on their syntax trees: every `from sbmlsim... import name`, every module of sbmlsim bound to a name and every attribute read from such a module, also a name set or read by its text (`monkeypatch.setattr(parallel, "pool", ...)`) and the code of a script in a string which a test runs in a process of its own. The set of these names is the committed file `sbmlsim_api.txt`, one `module:name` per line, sorted, so a new dependency on sbmlsim is a visible change of that file:

```bash
# write sbmlsim_api.txt after a change of the imports of sbmlsim
uv run python -m tests.test_sbmlsim_api
```

What sbmlsim kept private and the engines need is part of this package instead: the base of the models of the engines, `EngineModel`, with the flattening of a hierarchical model and the added parameters of a model, is a copy of the engine hooks of `SBMLModel` of sbmlsim 0.59.0, and the tests read the pools the simulator takes from `sbmlsim.parallel.pool` (`tests/pools.py`) rather than the state of the module.

## The names in use

| Module | Names |
|---|---|
| `sbmlsim` | `Q`, `cgroup`, `events`, `log`, `parallel` |
| `sbmlsim.cgroup` | `available_cpus` |
| `sbmlsim.console` | `console` |
| `sbmlsim.domains` | `DOMAIN`, `VALUE_SET_URL` |
| `sbmlsim.engine` | `UnsupportedModelError`, `import_core` |
| `sbmlsim.events` | `emit`, `recording` |
| `sbmlsim.log` | `enable_rich_logging` |
| `sbmlsim.memory` | `release_freed_memory` |
| `sbmlsim.model` | `AbstractModel`, `SBMLModel`, `load_model` |
| `sbmlsim.model.model_core` | `JACOBIAN`, `OPTIMIZE`, `runtime` |
| `sbmlsim.model.model_resources` | `Source` |
| `sbmlsim.model.symbols` | `EVENT_PREFIX`, `EventSymbols`, `ModelSymbols`, `TargetKind`, `read_document`, `selection_math` |
| `sbmlsim.model.tolerances` | `AbsoluteTolerance`, `StateTolerance`, `state_tolerances` |
| `sbmlsim.parallel` | `POOL_THRESHOLD`, `check_workers`, `in_worker`, `pool`, `resolve_workers`, `shared_payloads`, `shutdown`, `stop`, `worker_cache` |
| `sbmlsim.plot.chart` | `Chart`, `ChartAxis` |
| `sbmlsim.progress` | `activity`, `current_reporter`, `reporter`, `resolve` |
| `sbmlsim.resources` | `DEMO_SBML`, `HCTZ_SBML`, `MIDAZOLAM_SBML`, `REPRESSILATOR_SBML` |
| `sbmlsim.result` | `ScanResult`, `TimecourseResult` |
| `sbmlsim.result.scan` | `BLOCK`, `CHANGES`, `FLAGS`, `INDEX`, `LostErrors`, `MAX_ERRORS`, `POINT`, `STATUS`, `TIME`, `time_magnitudes`, `warn_failed` |
| `sbmlsim.result.timecourse` | `apply_weights`, `grid_weights`, `interpolate`, `without_states_before` |
| `sbmlsim.sbml_math` | `compile_math`, `math_formula` |
| `sbmlsim.simulation` | `Change`, `Custom`, `Dimension`, `Formula`, `Observable`, `ObservableKind`, `PK`, `Scan`, `Simulation`, `SteadyState` |
| `sbmlsim.simulation.sampling` | `references` |
| `sbmlsim.simulation.scan` | `DimensionKind`, `RESERVED` |
| `sbmlsim.simulator` | `Simulator` |
| `sbmlsim.simulator.formula` | `CompiledFormula`, `compile_formula`, `evaluate_reduced`, `reduce_formula` |
| `sbmlsim.simulator.plan` | `Assignment`, `OutputMode`, `Plan`, `PlanEvent`, `SteadyStatePlan`, `TIME_RTOL`, `model_units`, `preinit_targets`, `time_tolerance` |
| `sbmlsim.simulator.plans` | `SBMLPlanned`, `compile_scan`, `planning_model`, `simulation_plan` |
| `sbmlsim.uncertainty` | `Uncertain` |
| `sbmlsim.units` | `Quantity`, `UnitRegistry`, `UnitsInformation`, `ureg` |
| `sbmlsim.utils` | `timeit` |
