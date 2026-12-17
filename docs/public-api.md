# The public API of sbmlsim

`sbmlsim-compare` builds on sbmlsim and on the stable names of it only, so sbmlsim can change its internals without breaking this package: the simulations, scans and observables, the planner which compiles them into plans (`compile_scan`, `Plan`), the results (`ScanResult`, `TimecourseResult`), the symbols and units of a model and the units registry, the pools of `sbmlsim.parallel` and a few helpers.

## The rule

No file of the package, the tests, the examples and the scripts uses a private name of sbmlsim, i.e. a module or a name with a leading underscore (dunders such as `__version__` excepted). `tests/test_sbmlsim_api.py` checks it on their syntax trees: an import binds a name to its path in sbmlsim (`import sbmlsim.a.b` binds `sbmlsim`, `import sbmlsim.a.b as x` binds `x`, `from sbmlsim.a import b as c` binds `c`, whether `b` is a module, a class, a function or a constant), and every attribute chain rooted at a bound name is followed to its end, so `sbmlsim.model.model_sbml._flatten`, `model.model_sbml._flatten` and `SBMLModel._planning` are all caught. A name set or read by its text (`monkeypatch.setattr(parallel, "pool", ...)`, `monkeypatch.setattr("sbmlsim.a.b", ...)`) and the code of a script in a string which a test runs in a process of its own are scanned too, and a module of sbmlsim imported by its name as text (`importlib.import_module`, `__import__`) is refused, since the syntax tree cannot follow it. Every step of every path is one `parent:child` line of the committed file `sbmlsim_api.txt`, sorted, so a new dependency on sbmlsim is a visible change of that file. The scripts which recorded the results of libroadrunner before the switch to the engine core (`scripts/record_*.py` and `scripts/recording`, see `records/before-switch`) are not scanned and not type checked: they run in the environment of sbmlsim 0.59, a release with libroadrunner, and use names later releases remove. The names in use:

```bash
# write sbmlsim_api.txt after a change of the imports of sbmlsim
uv run python -m tests.test_sbmlsim_api
```

## The stable API of sbmlsim

sbmlsim documents the names other packages build on as its stable API, which keeps them within a minor release ([`docs/api-stability.md`](https://matthiaskoenig.github.io/sbmlsim/api-stability/) and `tests/test_api_stability.py` of sbmlsim). A copy of that list is `sbmlsim_stable_api.txt`, which `uv run python -m tests.test_sbmlsim_api --stable <sbmlsim checkout>` writes from a checkout of sbmlsim, and `tests/test_sbmlsim_api.py` checks that every name in use holds against it: a stable name, a module on the path of one, or an attribute of a stable object which is no part of sbmlsim (e.g. the methods of the console of rich), and that every name resolves in the installed sbmlsim. The one exception is `sbmlsim.fit.petab_v2`, the runners of sbmlsim's PEtab corpora, which the runners of the [PEtab corpora](corpora.md#the-petab-suites) reuse (`UNSTABLE` of the test, with the reason).

What sbmlsim keeps out of its stable API and the engines need is part of this package instead: the base of the models of the engines, `EngineModel`, with the flattening of a hierarchical model and the added parameters of a model, is a copy of the engine hooks of `SBMLModel` of sbmlsim 0.59.0; the helpers of the scan path which sbmlsim does not keep stable are copied into `sbmlsim_compare.util` (`shared_payloads` of `sbmlsim.parallel`, `warn_failed` and `time_magnitudes` of `sbmlsim.result.scan`, `release_freed_memory` of `sbmlsim.memory`, `timeit` of `sbmlsim.utils`, and the progress bar of a scan instead of `sbmlsim.progress`); and the tests read the pools the simulator takes from `sbmlsim.parallel.pool` (`tests/pools.py`) rather than the state of the module.

## The names in use

| Module | Names |
|---|---|
| `sbmlsim` | `Q`, `cgroup`, `console`, `credibility`, `domains`, `engine`, `events`, `fit`, `log`, `model`, `panel`, `panel_sbml`, `parallel`, `plot`, `resources`, `result`, `run`, `sbml_math`, `sensitivity`, `serve`, `simulation`, `simulator`, `uncertainty`, `units`, `verify`, `webapp` |
| `sbmlsim.cgroup` | `available_cpus` |
| `sbmlsim.console` | `console` |
| `sbmlsim.console.console` | `log`, `print`, `rule` |
| `sbmlsim.credibility` | `battery` |
| `sbmlsim.credibility.battery` | `BatteryRun`, `battery_settings_of`, `read_build`, `run_battery` |
| `sbmlsim.domains` | `DOMAIN`, `VALUE_SET_URL` |
| `sbmlsim.domains.VALUE_SET_URL` | `get` |
| `sbmlsim.engine` | `UnsupportedModelError`, `import_core` |
| `sbmlsim.events` | `emit`, `recording` |
| `sbmlsim.fit` | `petab_v2` |
| `sbmlsim.fit.petab_v2` | `benchmark`, `conversion`, `core`, `reader`, `symbols`, `testsuite` |
| `sbmlsim.fit.petab_v2.benchmark` | `AMICI_COMMIT`, `AMICI_URL`, `BENCHMARK_COMMIT`, `BENCHMARK_SETTINGS`, `BENCHMARK_URL`, `BenchmarkCollection`, `LLH_ABSOLUTE_TOLERANCE`, `LLH_RELATIVE_TOLERANCE`, `PROBLEM_SETTINGS`, `SIMULATION_TOLERANCE` |
| `sbmlsim.fit.petab_v2.benchmark.AMICI_URL` | `format` |
| `sbmlsim.fit.petab_v2.benchmark.BENCHMARK_URL` | `format` |
| `sbmlsim.fit.petab_v2.benchmark.PROBLEM_SETTINGS` | `get` |
| `sbmlsim.fit.petab_v2.conversion` | `SIMULATIONS_FILE`, `measurement_table` |
| `sbmlsim.fit.petab_v2.core` | `evaluate`, `read_problem` |
| `sbmlsim.fit.petab_v2.reader` | `PetabReader` |
| `sbmlsim.fit.petab_v2.reader.PetabReader` | `from_yaml` |
| `sbmlsim.fit.petab_v2.symbols` | `selections_of_formula` |
| `sbmlsim.fit.petab_v2.testsuite` | `CASE_SETTINGS`, `CONVERSION_ERROR`, `GROUP_DIRECTORIES`, `PETAB_SUITE_COMMIT`, `PETAB_SUITE_URL`, `PetabSuite` |
| `sbmlsim.fit.petab_v2.testsuite.PETAB_SUITE_URL` | `format` |
| `sbmlsim.log` | `enable_rich_logging` |
| `sbmlsim.model` | `AbstractModel`, `SBMLModel`, `load_model`, `model_core`, `model_resources`, `symbols`, `tolerances` |
| `sbmlsim.model.AbstractModel` | `LanguageType` |
| `sbmlsim.model.AbstractModel.LanguageType` | `SBML` |
| `sbmlsim.model.model_core` | `JACOBIAN`, `OPTIMIZE` |
| `sbmlsim.model.model_resources` | `Source` |
| `sbmlsim.model.model_resources.Source` | `from_source` |
| `sbmlsim.model.symbols` | `EVENT_PREFIX`, `EventSymbols`, `ModelSymbols`, `TargetKind`, `read_document`, `selection_math` |
| `sbmlsim.model.symbols.ModelSymbols` | `from_sbml` |
| `sbmlsim.model.symbols.TargetKind` | `COMPARTMENT`, `PARAMETER`, `SPECIES_AMOUNT`, `SPECIES_CONCENTRATION` |
| `sbmlsim.model.tolerances` | `AbsoluteTolerance`, `StateTolerance`, `state_tolerances` |
| `sbmlsim.model.tolerances.AbsoluteTolerance` | `of` |
| `sbmlsim.panel` | `Knob`, `Panel`, `PanelCurve`, `PanelDosing`, `PanelSimulation`, `dose_times` |
| `sbmlsim.panel_sbml` | `read_panels`, `write_panels` |
| `sbmlsim.parallel` | `POOL_THRESHOLD`, `check_workers`, `in_worker`, `pool`, `resolve_workers`, `shutdown`, `stop`, `worker_cache` |
| `sbmlsim.plot` | `chart` |
| `sbmlsim.plot.chart` | `Chart`, `ChartAxis` |
| `sbmlsim.resources` | `DEMO_SBML`, `HCTZ_SBML`, `MIDAZOLAM_SBML`, `REPRESSILATOR_SBML` |
| `sbmlsim.resources.DEMO_SBML` | `name`, `parent` |
| `sbmlsim.result` | `ScanResult`, `TimecourseResult`, `scan`, `timecourse` |
| `sbmlsim.result.ScanResult` | `combine`, `from_netcdf` |
| `sbmlsim.result.scan` | `BLOCK`, `CHANGES`, `FLAGS`, `INDEX`, `LostErrors`, `MAX_ERRORS`, `POINT`, `STATUS`, `TIME` |
| `sbmlsim.result.timecourse` | `apply_weights`, `grid_weights`, `interpolate`, `without_states_before` |
| `sbmlsim.run` | `execute` |
| `sbmlsim.sbml_math` | `compile_math`, `math_formula` |
| `sbmlsim.sensitivity` | `parameters` |
| `sbmlsim.sensitivity.parameters` | `parameters_from_sbml` |
| `sbmlsim.serve` | `export`, `runner` |
| `sbmlsim.serve.export` | `build_bundle` |
| `sbmlsim.serve.runner` | `ModelRegistry`, `knob_conversion`, `knob_factor`, `output_times`, `point_changes`, `time_factor` |
| `sbmlsim.serve.runner.ModelRegistry` | `of` |
| `sbmlsim.simulation` | `Change`, `Custom`, `Dimension`, `Formula`, `Observable`, `ObservableKind`, `PK`, `Scan`, `Simulation`, `SteadyState`, `sampling`, `scan` |
| `sbmlsim.simulation.ObservableKind` | `SCALAR`, `TIMECOURSE` |
| `sbmlsim.simulation.Scan` | `of` |
| `sbmlsim.simulation.Simulation` | `from_json` |
| `sbmlsim.simulation.sampling` | `references` |
| `sbmlsim.simulation.scan` | `DimensionKind`, `RESERVED` |
| `sbmlsim.simulation.scan.DimensionKind` | `MODELS`, `SIMULATIONS`, `VALUES` |
| `sbmlsim.simulator` | `Simulator`, `executor_core`, `formula`, `plan`, `plans`, `scales`, `simulator` |
| `sbmlsim.simulator.executor_core` | `request_of` |
| `sbmlsim.simulator.formula` | `CompiledFormula`, `compile_formula`, `evaluate_reduced`, `reduce_formula` |
| `sbmlsim.simulator.plan` | `Assignment`, `OutputMode`, `Plan`, `PlanEvent`, `SteadyStatePlan`, `TIME_RTOL`, `model_units`, `preinit_targets`, `time_tolerance` |
| `sbmlsim.simulator.plan.OutputMode` | `INTEGRATOR`, `TIMES` |
| `sbmlsim.simulator.plans` | `SBMLPlanned`, `compile_scan`, `planning_model`, `simulation_plan` |
| `sbmlsim.simulator.scales` | `typical_scales` |
| `sbmlsim.simulator.simulator` | `PLAN_CACHE`, `plan_key` |
| `sbmlsim.uncertainty` | `Uncertain` |
| `sbmlsim.units` | `Quantity`, `UnitRegistry`, `UnitsInformation`, `ureg` |
| `sbmlsim.units.UnitsInformation` | `from_sbml`, `from_sbml_doc` |
| `sbmlsim.units.ureg` | `Quantity`, `Unit` |
| `sbmlsim.verify` | `dump` |
| `sbmlsim.verify.dump` | `load` |
| `sbmlsim.webapp` | `assets` |
| `sbmlsim.webapp.assets` | `default_panel` |
