"""The PEtab test suite and the PEtab benchmark collection on every engine.

Both corpora are pinned to the commits sbmlsim pins and converted as sbmlsim
converts them (`sbmlsim.fit.petab_v2.testsuite.PetabSuite` and
`sbmlsim.fit.petab_v2.benchmark.BenchmarkCollection`, the cases and problems
of PEtab v1 to PEtab v2 with `petab.v2.petab1to2`), into the cache of the
corpus (`~/.cache/sbmlsim-compare/<corpus>/<commit>`, or the directory of
`SBMLSIM_COMPARE_PETAB_TESTSUITE` and `SBMLSIM_COMPARE_PETAB_BENCHMARK`).

A problem is simulated at the nominal values of its parameter table:

- the engine core reads, simulates and evaluates it in sbmlsim-core
  (`sbmlsim.fit.petab_v2.core`), the log-likelihood and `chi2` of PEtab and
  the simulation of every measurement;
- roadrunner, COPASI and AMICI simulate the experiments sbmlsim reads from the
  problem (`sbmlsim.fit.petab_v2.reader.PetabReader`: one `Simulation` per
  experiment, the models with the parameters of the parameter table, the
  estimated ones at their nominal values) through their executors, on the
  plans sbmlsim compiles, at the times of the measurements, and evaluate the
  observable and noise formulas of every measurement on the selections
  (`sbmlsim.simulator.formula.compile_formula`), a measurement at the time of
  a change on the state after it. The log-likelihood and `chi2` are the ones
  of the noise distributions of PEtab v2 (`normal`, `laplace`, `log-normal`,
  `log-laplace`, natural logarithms) over those values.

The simulations are compared with the ones of the corpus (the solution of a
case: within its `tol_simulations`; the simulations of the collection: within
1e-3 absolute and relative, as sbmlsim compares them), the log-likelihood
with the reference (the `llh` of the solution within `tol_llh`; the
log-likelihood of AMICI of the collection within 1e-3 absolute and 1e-6
relative), and the simulations of every engine with those of the engine core
by the scaled difference of sbmlsim's benchmark, per observable and
experiment. The outcome is `pass`, `tolerance`, `error` (the problem cannot be
read or simulated) or `conversion` (it could not be converted to PEtab v2).
"""

from __future__ import annotations

import logging
import math
import time
import warnings
from collections import defaultdict, deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd
import yaml
from sbmlsim.fit.petab_v2.benchmark import (
    AMICI_COMMIT,
    AMICI_URL,
    BENCHMARK_COMMIT,
    BENCHMARK_SETTINGS,
    BENCHMARK_URL,
    LLH_ABSOLUTE_TOLERANCE,
    LLH_RELATIVE_TOLERANCE,
    PROBLEM_SETTINGS,
    SIMULATION_TOLERANCE,
    BenchmarkCollection,
)
from sbmlsim.fit.petab_v2.conversion import SIMULATIONS_FILE, measurement_table
from sbmlsim.fit.petab_v2.testsuite import (
    CASE_SETTINGS,
    CONVERSION_ERROR,
    GROUP_DIRECTORIES,
    PETAB_SUITE_COMMIT,
    PETAB_SUITE_URL,
    PetabSuite,
)

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora.cache import corpus_path, download, fetch_archive

logger = logging.getLogger(__name__)

#: the names of the corpora
TESTSUITE: Final[str] = "petab-testsuite"
BENCHMARK: Final[str] = "petab-benchmark"

#: the environment variables which point at the corpora instead of the cache
TESTSUITE_VARIABLE: Final[str] = "SBMLSIM_COMPARE_PETAB_TESTSUITE"
BENCHMARK_VARIABLE: Final[str] = "SBMLSIM_COMPARE_PETAB_BENCHMARK"

#: the groups of the cases of the suite which are run, by their directory
TESTSUITE_GROUPS: Final[tuple[str, ...]] = ("sbml", "v1/sbml")

#: the outcomes of a problem
PASS = "pass"
TOLERANCE = "tolerance"
ERROR = "error"
CONVERSION = "conversion"

#: the experiment of a measurement which names none, as sbmlsim reads it
DEFAULT_EXPERIMENT: Final[str] = "default_experiment"


@dataclass(frozen=True)
class Problem:
    """A problem of a PEtab corpus with its references.

    Attributes:
        corpus: the corpus.
        version: its commit.
        pid: the id of the problem in the corpus, e.g. `sbml/0001` or a name
            of the collection.
        root: the directory of the corpus, which the files are relative to.
        yaml_file: the YAML file of the problem in PEtab v2, `None` when it
            could not be converted.
        settings: the settings of the simulation (`FitSettings`).
        expected: the simulation of every measurement of the corpus, in the
            order of the measurement table, `NaN` for one without.
        simulation_tolerance: the absolute and relative tolerance of a
            simulation.
        llh: the log-likelihood of the reference, `None` without one.
        llh_tolerance: its absolute and relative tolerance.
        chi2: the chi2 of the reference, `None` without one.
        chi2_tolerance: its absolute tolerance.
        error: why the problem could not be converted.
    """

    corpus: str
    version: str
    pid: str
    root: Path
    yaml_file: Path | None
    settings: Any
    expected: np.ndarray | None = None
    simulation_tolerance: tuple[float, float] = (0.0, 0.0)
    llh: float | None = None
    llh_tolerance: tuple[float, float] = (0.0, 0.0)
    chi2: float | None = None
    chi2_tolerance: float = 0.0
    error: str = ""


# --- the corpora ---


def testsuite_path(commit: str = PETAB_SUITE_COMMIT) -> Path:
    """Get the directory of the cases of a commit of the PEtab test suite."""
    return corpus_path(TESTSUITE, commit, TESTSUITE_VARIABLE)


def fetch_testsuite(commit: str = PETAB_SUITE_COMMIT) -> Path:
    """Get the cases of the PEtab test suite, downloaded and converted once."""
    path = testsuite_path(commit)
    if not path.is_dir():
        fetch_archive(
            PETAB_SUITE_URL.format(commit=commit),
            path,
            members="petabtests/cases",
            prepare=lambda staging: PetabSuite(path=staging, commit=commit).convert(),
        )
    return path


def benchmark_path(commit: str = BENCHMARK_COMMIT) -> Path:
    """Get the directory of a commit of the benchmark collection."""
    return corpus_path(BENCHMARK, commit, BENCHMARK_VARIABLE)


def fetch_benchmark(commit: str = BENCHMARK_COMMIT) -> Path:
    """Get the benchmark collection, downloaded and converted once, with the references of AMICI."""
    path = benchmark_path(commit)
    if not (path / "problems").is_dir():
        fetch_archive(
            BENCHMARK_URL.format(commit=commit), path / "problems", "problems"
        )
    if not (path / "amici.yaml").is_file():
        download(AMICI_URL.format(commit=AMICI_COMMIT), path / "amici.yaml")
    BenchmarkCollection(path=path, commit=commit).convert()
    return path


def testsuite_problems(
    root: Path, ids: Sequence[str] | None = None, commit: str = PETAB_SUITE_COMMIT
) -> Iterator[Problem]:
    """Get the cases of the models of the PEtab test suite, `sbml/0001` and `v1/sbml/0001`."""
    selected = set(ids) if ids else None
    for group in TESTSUITE_GROUPS:
        directory = root / GROUP_DIRECTORIES[group]
        if not directory.is_dir():
            continue
        for case in sorted(p for p in directory.iterdir() if p.name.isdigit()):
            pid = f"{group}/{case.name}"
            if selected is not None and pid not in selected:
                continue
            yield testsuite_problem(root, pid, commit)


def testsuite_problem(
    root: Path, pid: str, commit: str = PETAB_SUITE_COMMIT
) -> Problem:
    """Get a case of the PEtab test suite by its id, e.g. `sbml/0001`."""
    group, _, cid = pid.rpartition("/")
    case = root / GROUP_DIRECTORIES[group] / cid
    base = Problem(
        corpus=TESTSUITE,
        version=commit,
        pid=pid,
        root=root,
        yaml_file=None,
        settings=CASE_SETTINGS,
    )
    if (case / CONVERSION_ERROR).is_file():
        error = (case / CONVERSION_ERROR).read_text(encoding="utf-8").strip()
        return _replace(base, error=error)
    solution = yaml.safe_load(
        (case / f"_{cid}_solution.yaml").read_text(encoding="utf-8")
    )
    expected = pd.concat(
        [pd.read_csv(case / name, sep="\t") for name in solution["simulation_files"]],
        ignore_index=True,
    )
    yaml_file = case / f"_{cid}.yaml"
    measurements = measurement_table(case)
    return _replace(
        base,
        yaml_file=yaml_file,
        expected=_matched(measurements, expected),
        simulation_tolerance=(float(solution["tol_simulations"]), 0.0),
        llh=float(solution["llh"]),
        llh_tolerance=(float(solution["tol_llh"]), 0.0),
        chi2=float(solution["chi2"]),
        chi2_tolerance=float(solution["tol_chi2"]),
    )


def benchmark_problems(
    root: Path, ids: Sequence[str] | None = None, commit: str = BENCHMARK_COMMIT
) -> Iterator[Problem]:
    """Get the problems of the benchmark collection, without the ones sbmlsim excludes."""
    collection = BenchmarkCollection(path=root, commit=commit)
    selected = set(ids) if ids else None
    for name in collection.problem_names():
        if selected is not None and name not in selected:
            continue
        yield benchmark_problem(root, name, commit)


def benchmark_problem(root: Path, name: str, commit: str = BENCHMARK_COMMIT) -> Problem:
    """Get a problem of the benchmark collection by its name."""
    collection = BenchmarkCollection(path=root, commit=commit)
    problem = collection.problem(name)
    base = Problem(
        corpus=BENCHMARK,
        version=commit,
        pid=name,
        root=root,
        yaml_file=None,
        settings=PROBLEM_SETTINGS.get(name, BENCHMARK_SETTINGS),
        simulation_tolerance=(SIMULATION_TOLERANCE, SIMULATION_TOLERANCE),
        llh=collection.references().get(name),
        llh_tolerance=(LLH_ABSOLUTE_TOLERANCE, LLH_RELATIVE_TOLERANCE),
    )
    if not problem.v2_dir.is_dir():
        error = (
            problem.conversion_error.read_text(encoding="utf-8").strip()
            if problem.conversion_error.is_file()
            else "the problem was not converted to PEtab v2"
        )
        return _replace(base, error=error)
    yaml_file = next(iter(sorted(problem.v2_dir.glob("*.yaml"))))
    expected = None
    if (problem.v2_dir / SIMULATIONS_FILE).is_file():
        expected = _matched(
            measurement_table(problem.v2_dir),
            pd.read_csv(problem.v2_dir / SIMULATIONS_FILE, sep="\t"),
        )
    return _replace(base, yaml_file=yaml_file, expected=expected)


def _replace(problem: Problem, **changes: Any) -> Problem:
    """Get a problem with other fields."""
    from dataclasses import replace

    return replace(problem, **changes)


def _ids(table: pd.DataFrame, column: str) -> list[str]:
    """Get a column of ids as text, empty for a missing value or column."""
    if column not in table:
        return [""] * len(table)
    return table[column].astype(object).fillna("").astype(str).tolist()


#: the columns which identify the simulation of a measurement, and the ones of
#: them which are ids
_KEY_COLUMNS: tuple[str, ...] = ("observableId", "experimentId", "time")
_ID_COLUMNS: tuple[str, ...] = ("observableId", "experimentId")


def _keys(table: pd.DataFrame) -> list[tuple[str, str, float]]:
    """Get the observable, the experiment and the time of every row of a table."""
    times = (
        table["time"].to_numpy(dtype=float) if "time" in table else np.zeros(len(table))
    )
    return list(
        zip(
            _ids(table, "observableId"),
            _ids(table, "experimentId"),
            (float(t) for t in times),
            strict=True,
        )
    )


def _same_or_renamed(ids: Sequence[str], other: Sequence[str]) -> bool:
    """Whether two columns of ids agree row by row, up to a renaming.

    The ids are renamed when the columns have no id in common and every id of
    `other` stands for one id of `ids`.
    """
    if list(ids) == list(other):
        return True
    if set(ids) & set(other):
        return False
    original: dict[str, str] = {}
    return all(original.setdefault(b, a) == a for a, b in zip(ids, other, strict=True))


def _in_order(measurements: pd.DataFrame, expected: pd.DataFrame) -> bool:
    """Whether the simulations are row by row the ones of the measurements, up to renamed ids."""
    if len(measurements) != len(expected):
        return False
    if not np.allclose(
        measurements["time"].to_numpy(dtype=float),
        expected["time"].to_numpy(dtype=float),
        equal_nan=True,
    ):
        return False
    return all(
        _same_or_renamed(_ids(measurements, column), _ids(expected, column))
        for column in _ID_COLUMNS
    )


def _with_observables_of(
    measurements: pd.DataFrame, expected: pd.DataFrame
) -> pd.DataFrame:
    """Rename the observables of the simulations to the ones of the measurements.

    An id which is no observable of the measurements is the observable whose
    id it starts or ends with, if there is exactly one (a table of the
    collection names an observable without its prefix or with its parameters
    and conditions).
    """
    observables = set(_ids(measurements, "observableId"))
    renamed: dict[str, str] = {}
    for sid in set(_ids(expected, "observableId")) - observables:
        candidates = [o for o in observables if sid.startswith(o) or o.endswith(sid)]
        if len(candidates) == 1:
            renamed[sid] = candidates[0]
    if not renamed:
        return expected
    expected = expected.copy()
    expected["observableId"] = expected["observableId"].astype(str).replace(renamed)
    return expected


def _matched(measurements: pd.DataFrame, expected: pd.DataFrame) -> np.ndarray:
    """Get the simulation of the corpus of every measurement, in the order of the measurements.

    A table of the simulations which has the observables and the times of the
    measurements row by row is in their order, even where the problem renamed
    its observables or experiments afterwards; otherwise a simulation is found
    by the observable, the experiment and the time of its measurement, the
    replicates in their order, `NaN` for a measurement without one. This is
    the matching of sbmlsim's runner of the collection.
    """
    values = expected["simulation"].to_numpy(dtype=float)
    if _in_order(measurements, expected):
        return values
    queues: dict[tuple[str, str, float], deque[float]] = defaultdict(deque)
    for key, value in zip(
        _keys(_with_observables_of(measurements, expected)), values, strict=True
    ):
        queues[key].append(float(value))
    matched = [
        queues[key].popleft() if queues.get(key) else math.nan
        for key in _keys(measurements)
    ]
    return np.asarray(matched, dtype=float)


# --- the evaluation ---


@dataclass
class Evaluation:
    """A problem simulated by one engine at its nominal values.

    Attributes:
        simulations: the simulation of every measurement, in the order of the
            measurement table.
        curves: the observable and the experiment of every measurement.
        llh: the log-likelihood.
        chi2: the chi2.
        timings: the seconds of the phases, `load` (read and compile), the
            sub-steps of the load of an engine which times them
            (`backends.load_phases`, `convert` and `instantiate` of OpenCOR)
            and `simulate` (evaluate the experiments, observables and likelihood).
    """

    simulations: np.ndarray
    curves: list[tuple[str, str]]
    llh: float
    chi2: float
    timings: dict[str, float]
    absolute_tolerances: list[dict[str, Any]] | None = None
    native_models: dict[str, dict[str, Any]] | None = None


def evaluate_core(problem: Problem) -> Evaluation:
    """Evaluate a problem in sbmlsim-core.

    Raises:
        ValueError: if a simulation failed.
    """
    from sbmlsim.engine import UnsupportedModelError, import_core
    from sbmlsim.fit.petab_v2 import core

    if problem.yaml_file is None:
        raise ValueError(problem.error)
    started = time.perf_counter()
    bindings = import_core()
    try:
        read = core.read_problem(
            problem.yaml_file, problem.settings, backend="native-c"
        )
    except (bindings.UnsupportedError, bindings.CompileError) as err:
        raise UnsupportedModelError(str(err)) from err
    metadata = read.simulation_metadata
    curves = list(zip(metadata["observableId"], metadata["experimentId"], strict=True))
    load = time.perf_counter() - started
    builds = {}
    for model_id, item in read.model_provenance.items():
        if item["backend"] != "native-c" or not item["native_c"]:
            raise ValueError(f"PEtab model {model_id} did not load a native C library")
        builds[model_id] = item["native_c"]
    if not builds:
        raise ValueError("PEtab problem has no verified native C model")
    return _nominal_numeric(read, curves, builds, load)


def _nominal_numeric(
    read: Any, curves: list[tuple[str, str]], builds: dict, load: float
) -> Evaluation:
    """Collect a nominal evaluation with owned native values and prepared curve keys."""
    started = time.perf_counter()
    evaluation = read.evaluate(simulation_table=False)
    simulate = time.perf_counter() - started
    if evaluation["failures"]:
        raise ValueError(
            "; ".join(
                f"simulation {index}: {message}"
                for index, message in evaluation["failures"]
            )
        )
    return Evaluation(
        simulations=evaluation["simulated"],
        curves=curves,
        llh=float(evaluation["llh"]),
        chi2=float(evaluation["chi2"]),
        native_models=builds,
        timings={"load": load, "simulate": simulate},
    )


def _log_likelihood(
    distribution: str, measured: float, simulated: float, sigma: float
) -> tuple[float, float]:
    """Get the log-likelihood of a measurement and its squared residual, PEtab v2.

    The simulation is the median of the distribution and `sigma` its scale:
    the standard deviation of `normal`, of the natural logarithm for
    `log-normal`, and the scale of `laplace` and of `log-laplace`.
    """
    if distribution in ("log-normal", "log-laplace"):
        residual = (math.log(measured) - math.log(simulated)) / sigma
        jacobian = math.log(measured)
    else:
        residual = (measured - simulated) / sigma
        jacobian = 0.0
    if distribution in ("normal", "log-normal"):
        llh = -0.5 * math.log(2 * math.pi * sigma**2) - 0.5 * residual**2 - jacobian
    elif distribution in ("laplace", "log-laplace"):
        llh = -math.log(2 * sigma) - abs(residual) - jacobian
    else:
        raise ValueError(
            f"The noise distribution '{distribution}' is not one of PEtab v2."
        )
    return llh, residual**2


def _formula_value(formula: Any, env: Mapping[str, float]) -> float:
    """Evaluate a compiled formula on the values of its symbols."""
    return float(formula.evaluate([env[symbol] for symbol in formula.symbols]))


#: the extension of PEtab of sbmlsim, which the core reads
SBMLSIM_EXTENSION: Final[str] = "sbmlsim"


def refusal(problem: Problem, engine: str | None = None) -> str | None:
    """Get why the other engines do not evaluate a problem as the core does, `None` when they do.

    The other engines evaluate the observables and the noise of PEtab v2
    themselves and read nothing of the extension `sbmlsim` of a problem (its
    settings, versioned parameters, kinds and weights of the data), which the
    core reads, nor a measurement at a change on the state before it.
    """
    value = getattr(
        problem.settings.data_at_change, "value", problem.settings.data_at_change
    )
    if value != "after":
        return (
            f"a measurement at a change is read on the state '{value}' it, the "
            "other engines read the state after it as PEtab does"
        )
    if problem.yaml_file is not None:
        config = yaml.safe_load(problem.yaml_file.read_text(encoding="utf-8")) or {}
        if engine == "opencor":
            for source in _sbml_files(config, problem.yaml_file):
                if reason := backends.model_refusal(engine, m.model_size(source)):
                    return reason
        if SBMLSIM_EXTENSION in (config.get("extensions") or {}):
            return (
                "the problem carries the extension 'sbmlsim', which only the engine "
                "core evaluates"
            )
    return None


def evaluate_engine(problem: Problem, engine: str) -> Evaluation:
    """Simulate a problem with roadrunner, COPASI or AMICI, see the module.

    Raises:
        ValueError: if the problem cannot be read or a simulation fails.
    """
    from sbmlsim.fit.petab_v2.reader import PetabReader
    from sbmlsim.fit.petab_v2.symbols import selections_of_formula
    from sbmlsim.model import AbstractModel
    from sbmlsim.simulation import Simulation
    from sbmlsim.simulator.formula import compile_formula

    if problem.yaml_file is None:
        raise ValueError(problem.error)
    refused = refusal(problem, engine)
    if refused:
        raise NotImplementedError(refused)
    started = time.perf_counter()
    reader = PetabReader.from_yaml(problem.yaml_file)
    petab_problem = reader.petab_problem
    measurements = list(petab_problem.measurements)
    rows = reader.measurement_rows()
    sbml_models = {
        model.model_id: getattr(model, "sbml_model", None)
        for model in petab_problem.models
    }
    nominal = {
        parameter.id: float(parameter.nominal_value)
        for parameter in petab_problem.parameters
        if parameter.estimate and parameter.nominal_value is not None
    }
    models: dict[str, AbstractModel] = {}
    for model_id, model in reader.models().items():
        added = dict(model.parameters or {})
        models[model_id] = AbstractModel(
            source=str(reader.model_source(model_id)),
            sid=model_id,
            language_type=AbstractModel.LanguageType.SBML,
            changes={
                **model.changes,
                **{pid: v for pid, v in nominal.items() if pid not in added},
            },
            parameters={
                **added,
                **{pid: v for pid, v in nominal.items() if pid in added},
            },
        )
    observables = {o.id: o for o in petab_problem.observables}
    tasks = reader.tasks()

    # the formulas of every measurement and the symbols of its experiment
    plans: list[tuple[str, Any, dict[str, Any], Any, dict[str, Any], str, str]] = []
    symbols: dict[str, set[str]] = defaultdict(set)
    times: dict[str, set[float]] = defaultdict(set)
    compiled: dict[str, Any] = {}

    def compile_(text: str) -> Any:
        if text not in compiled:
            compiled[text] = compile_formula(text)
        return compiled[text]

    for measurement, (key, position) in zip(measurements, rows, strict=True):
        experiment = measurement.experiment_id or DEFAULT_EXPERIMENT
        model_id = tasks[f"task_{experiment}"].model_id
        observable_model = reader.observable_model(key)
        if observable_model is None:
            formula = compile_(
                selections_of_formula(
                    str(observables[measurement.observable_id].formula),
                    sbml_models[model_id],
                )
            )
            places: dict[str, Any] = {}
        else:
            formula = compile_(observable_model.formula)
            places = dict(
                zip(
                    observable_model.placeholders,
                    observable_model.placeholder_values[position]
                    if observable_model.placeholders
                    else (),
                    strict=True,
                )
            )
        noise = reader.noise_model(key)
        noise_places = dict(
            zip(
                noise.placeholders,
                noise.placeholder_values[position] if noise.placeholders else (),
                strict=True,
            )
        )
        noise_formula = compile_(noise.formula)
        needed = set(formula.symbols) - set(places)
        needed |= set(noise_formula.symbols) - set(noise_places) - {noise.observable}
        for value in (*places.values(), *noise_places.values()):
            if isinstance(value, str):
                needed |= set(compile_(value).symbols)
        defaults = {p.pid: float(p.value) for p in noise.parameters}
        symbols[experiment] |= needed - set(defaults)
        times[experiment].add(float(measurement.time))
        plans.append(
            (
                experiment,
                formula,
                places,
                noise_formula,
                {
                    "places": noise_places,
                    "observable": noise.observable,
                    "defaults": defaults,
                },
                noise.distribution.value,
                measurement.observable_id,
            )
        )

    simulations = reader.simulations()
    absolute, relative = tolerances(problem.settings)
    settings = {"absolute_tolerance": absolute, "relative_tolerance": relative}
    simulator = backends.simulator(engine, n_workers=1, **settings)
    loaded: dict[str, Any] = {}
    load = time.perf_counter() - started
    phases: dict[str, float] = {}
    results: dict[str, tuple[np.ndarray, list[str]]] = {}

    def experiment_simulation(experiment: str) -> Simulation:
        simulation = simulations[experiment]
        output = sorted(times[experiment])
        finite = [t for t in output if math.isfinite(t)]
        return Simulation(
            start=simulation.start,
            end=max([float(simulation.end), *finite]),
            time_unit=simulation.time_unit,
            preinit_changes=simulation.preinit_changes,
            changes=simulation.changes,
            presimulation=simulation.presimulation,
            times=output,
            time_shift=simulation.time_shift,
        )

    for experiment, needed in symbols.items():
        model_id = tasks[f"task_{experiment}"].model_id
        if model_id not in loaded:
            load_started = time.perf_counter()
            loaded[model_id] = simulator.load(models[model_id])
            for phase, seconds in backends.load_phases(loaded[model_id]).items():
                phases[phase] = phases.get(phase, 0.0) + seconds
            load += time.perf_counter() - load_started
        model = loaded[model_id]
        timed = experiment_simulation(experiment)
        model.set_selections(["time", *sorted(needed)])
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            result = simulator.simulate(model, timed)
        results[experiment] = (
            np.asarray(result.values, dtype=float),
            list(result.columns),
        )

    values: list[float] = []
    llh = 0.0
    chi2 = 0.0
    for (
        experiment,
        formula,
        places,
        noise_formula,
        noise,
        distribution,
        _,
    ), measurement in zip(plans, measurements, strict=True):
        table, columns = results[experiment]
        t = float(measurement.time)
        # the state after a change at the time of the measurement is the last
        # row of its time
        rows_at = (
            np.flatnonzero(table[:, 0] == t) if math.isfinite(t) else [len(table) - 1]
        )
        if len(rows_at) == 0:
            raise ValueError(f"The simulation of '{experiment}' has no output at {t}.")
        row = table[rows_at[-1]]
        env = {**noise["defaults"], **dict(zip(columns, row, strict=True))}
        for name, value in places.items():
            env[name] = (
                value
                if not isinstance(value, str)
                else _formula_value(compile_(value), env)
            )
        simulated = _formula_value(formula, env)
        values.append(simulated)
        noise_env = dict(env)
        for name, value in noise["places"].items():
            noise_env[name] = (
                value
                if not isinstance(value, str)
                else _formula_value(compile_(value), env)
            )
        if noise["observable"]:
            noise_env[noise["observable"]] = simulated
        sigma = _formula_value(noise_formula, noise_env)
        measured = float(measurement.measurement)
        if math.isnan(measured):
            continue
        term, square = _log_likelihood(distribution, measured, simulated, sigma)
        llh += term
        chi2 += square
    evaluated = Evaluation(
        simulations=np.asarray(values, dtype=float),
        curves=[(m_.observable_id, m_.experiment_id or "") for m_ in measurements],
        llh=llh,
        chi2=chi2,
        timings={
            "load": load,
            **phases,
            "simulate": time.perf_counter() - started - load,
        },
    )
    if engine == "opencor":
        weights = []
        for experiment, needed in symbols.items():
            model = loaded[tasks[f"task_{experiment}"].model_id]
            model.set_selections(["time", *sorted(needed)])
            for entry in backends.applied_tolerances(
                model,
                simulator,
                experiment_simulation(experiment),
                replay=len(symbols) > 1,
            ):
                weights.append(
                    {"experiment": experiment, **_petab_weights(entry, absolute)}
                )
        return replace(evaluated, absolute_tolerances=weights)
    return evaluated


def _columns(evaluation: Evaluation) -> dict[str, np.ndarray]:
    """Get the simulations of an evaluation by observable and experiment."""
    columns: dict[str, list[float]] = defaultdict(list)
    for (observable, experiment), value in zip(
        evaluation.curves, evaluation.simulations, strict=True
    ):
        columns[f"{observable} in {experiment or DEFAULT_EXPERIMENT}"].append(
            float(value)
        )
    return {name: np.asarray(v, dtype=float) for name, v in columns.items()}


def model_size(problem: Problem) -> dict[str, int] | None:
    """Get the size of the first SBML model referenced by the problem."""
    return _model_inputs(problem)[0]


def _model_inputs(problem: Problem) -> tuple[dict[str, int] | None, list[str]]:
    """Get the size of the first SBML model and the hashes of all referenced SBML inputs."""
    if problem.yaml_file is None:
        return None, []
    try:
        config = yaml.safe_load(problem.yaml_file.read_text(encoding="utf-8")) or {}
    except OSError, yaml.YAMLError:
        return None, []
    paths = list(_sbml_files(config, problem.yaml_file))
    if not paths:
        return None, []
    first, size = m.model_digest_and_size(paths[0])
    if first is None or len(paths) != len(config.get("model_files") or {}):
        return size, []
    try:
        hashes = [first, *(m.file_sha256(path) for path in paths[1:])]
    except OSError:
        # An incomplete set cannot identify the problem's model inputs.
        hashes = []
    return size, hashes


def _sbml_files(config: Mapping[str, Any], yaml_file: Path) -> Iterator[Path]:
    """Get the referenced SBML files of the problem in declaration order."""
    for entry in (config.get("model_files") or {}).values():
        if isinstance(entry, dict) and str(entry.get("language", "sbml")) == "sbml":
            location = entry.get("location")
            if location:
                yield yaml_file.parent / str(location)


def _petab_weights(entry: dict[str, Any], absolute: float) -> dict[str, Any]:
    """Compare OpenCOR's applied scalar with the PEtab scalar in native state coordinates.

    The general mapper resolves the Python SBMLModel's per-state tolerance and
    its conversion to the CellML solver coordinate for this particular call.
    PEtab passes one scalar directly to CVodeSStolerances instead. Keep the
    OpenCOR settings and coverage proof and express its applied scalar in each
    corresponding native coordinate.
    """
    report = entry["weights"]
    if report.get("initial_sample"):
        return entry
    states = []
    matches = bool(report.get("equivalent"))
    for state in report.get("states", []):
        mapped = state["core_target"]
        if mapped is None or state["sbml"] is None:
            matches = False
            states.append(state)
            continue
        applied = mapped * (report["scalar"] / state["target"])
        states.append(
            {**state, "core_target": absolute, "applied_in_core_coordinate": applied}
        )
        matches = matches and applied == absolute
    return {
        **entry,
        "weights": {
            **report,
            "states": states,
            "core_reference": m.PETAB_CORE_WEIGHT_REFERENCE,
            "core_scalar": absolute,
            "equivalent": bool(states) and matches,
        },
    }


def tolerances(settings: Any) -> tuple[float, float]:
    """Get the absolute and relative tolerance of the settings of a problem.

    The absolute tolerance of the settings is a number or one per kind of
    state (`AbsoluteTolerance`), whose smallest one is the absolute tolerance
    the measurement records and the other engines are given (COPASI and AMICI
    take one tolerance, roadrunner and the core compute one per state from
    it).
    """
    absolute = settings.absolute_tolerance
    if not isinstance(absolute, int | float):
        absolute = absolute.smallest()
    return float(absolute), float(settings.relative_tolerance)


def _within(value: float, reference: float, absolute: float, relative: float) -> bool:
    """Whether a value is within the tolerances of a reference."""
    return abs(value - reference) <= absolute + relative * abs(reference)


def run_problem(
    problem: Problem, engine: str, core: Evaluation | None = None
) -> tuple[dict[str, Any], Evaluation | None]:
    """Run a problem on an engine and measure it.

    Args:
        problem: the problem.
        engine: the engine.
        core: the evaluation of the engine core, which the agreement with the
            core is measured against.

    Returns:
        The measurement and the evaluation, `None` without one.
    """
    absolute, relative = tolerances(problem.settings)
    reference_file = (
        str(problem.yaml_file.relative_to(problem.root)) if problem.yaml_file else None
    )
    size, sbml_hashes = _model_inputs(problem)
    simulation: dict[str, Any] = {
        "kind": "petab",
        "tolerances": {"absolute": absolute, "relative": relative},
        "reference": reference_file,
    }

    native_models = None

    def document(
        status: dict[str, Any],
        timings: Mapping[str, float] | None = None,
        reference: dict[str, Any] | None = None,
        against_core: dict[str, Any] | None = None,
        values: Mapping[str, float | None] | None = None,
    ) -> dict[str, Any]:
        return m.measurement(
            corpus=problem.corpus,
            corpus_version=problem.version,
            model_id=problem.pid,
            source=reference_file or problem.pid,
            sha256=m.file_sha256(problem.yaml_file) if problem.yaml_file else None,
            simulation=simulation,
            engine=engine,
            native_models=native_models,
            status=status,
            timings={k: m.timing([v], calls=1) for k, v in (timings or {}).items()},
            agreement_core=against_core,
            agreement_reference=reference,
            values=values,
            size=size,
            sbml_hashes=sbml_hashes,
        )

    if problem.yaml_file is None:
        return document(
            m.status(m.FAILED, problem.error[:300] or "not converted", CONVERSION)
        ), None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            evaluation = (
                evaluate_core(problem)
                if engine == backends.CORE
                else evaluate_engine(problem, engine)
            )
    except Exception as err:  # every failure is the outcome of the problem
        logger.debug("'%s' on '%s' failed", problem.pid, engine, exc_info=True)
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        message = f"{type(err).__name__}: {str(err).strip()}"[:300]
        return document(m.status(code, message, ERROR)), None

    native_models = evaluation.native_models
    if evaluation.absolute_tolerances is not None:
        simulation["absolute_tolerances"] = {"timed": evaluation.absolute_tolerances}
    expected = problem.expected
    reference = None
    failures: list[str] = []
    if expected is not None:
        sim_abs, sim_rel = problem.simulation_tolerance
        known = ~np.isnan(expected)
        if not known.all():
            failures.append(
                f"{int(np.sum(~known))} of {known.size} measurements have no "
                "simulation in the corpus"
            )
        reference = m.pointwise_agreement(
            {"simulation": expected[known]},
            {"simulation": evaluation.simulations[known]},
            sim_abs,
            sim_rel,
        )
        reference["criterion"]["kind"] = "petab"
        if not reference["passed"]:
            failures.append(
                f"simulations differ by up to {reference['max_abs']:.3g} "
                f"(tolerance {sim_abs:g} + {sim_rel:g} |c|)"
            )
    if problem.llh is not None and not _within(
        evaluation.llh, problem.llh, *problem.llh_tolerance
    ):
        failures.append(f"llh {evaluation.llh:.10g}, the reference {problem.llh:.10g}")
    if problem.chi2 is not None and not _within(
        evaluation.chi2, problem.chi2, problem.chi2_tolerance, 0.0
    ):
        failures.append(
            f"chi2 {evaluation.chi2:.10g}, the reference {problem.chi2:.10g}"
        )
    if reference is not None:
        reference["passed"] = not failures
    passed = not failures
    against_core = (
        m.scaled_agreement(_columns(core), _columns(evaluation), absolute)
        if core is not None and engine != backends.CORE
        else None
    )
    values = {
        "llh": evaluation.llh,
        "llh_reference": problem.llh,
        "chi2": evaluation.chi2,
        "chi2_reference": problem.chi2,
    }
    return (
        document(
            m.status(
                m.OK, "; ".join(failures)[:300] or None, PASS if passed else TOLERANCE
            ),
            evaluation.timings,
            reference,
            against_core,
            values,
        ),
        evaluation,
    )


def failed_documents(
    problem: Problem, engines: Sequence[str], message: str, outcome: str
) -> list[dict[str, Any]]:
    """Get the measurements of a problem which did not answer, one per engine.

    Args:
        problem: the problem.
        engines: the engines.
        message: why the problem did not answer, e.g. its time limit.
        outcome: the outcome, e.g. `time_limit`.
    """
    absolute, relative = tolerances(problem.settings)
    reference_file = (
        str(problem.yaml_file.relative_to(problem.root)) if problem.yaml_file else None
    )
    size, sbml_hashes = _model_inputs(problem)
    return [
        m.measurement(
            corpus=problem.corpus,
            corpus_version=problem.version,
            model_id=problem.pid,
            source=reference_file or problem.pid,
            sha256=m.file_sha256(problem.yaml_file) if problem.yaml_file else None,
            simulation={
                "kind": "petab",
                "tolerances": {"absolute": absolute, "relative": relative},
                "reference": reference_file,
            },
            engine=engine,
            status=m.status(m.FAILED, message, outcome),
            size=size,
            sbml_hashes=sbml_hashes,
        )
        for engine in engines
    ]


def run_engines(
    problem: Problem,
    engines: Sequence[str],
    finished: Callable[[Sequence[dict[str, Any]]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run a problem on engines, the engine core first so the others are compared with it.

    Args:
        problem: the problem.
        engines: the engines, in the order of `backends.ENGINES`.
        finished: called with the measurements of the engines which finished
            after every engine, see `corpora.spool_writer`.
    """
    core: Evaluation | None = None
    documents = []
    for engine in engines:
        document, evaluation = run_problem(problem, engine, core)
        if engine == backends.CORE:
            core = evaluation
        documents.append(document)
        if finished is not None:
            finished(documents)
    return documents
