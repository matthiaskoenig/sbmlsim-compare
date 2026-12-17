"""The tasks of the native benchmark, `nativetask/1`: one simulation which three paths measure.

A task is written by Python, from the simulation of a model the Python path
of sbmlsim runs, and read by the Rust and the C++ path. Per model it is a
directory `<out>/<corpus>/<model id>/` of

- `model.xml`, the SBML the engine compiles (`SBMLModel.engine_sbml`, the
  SBML of the model with the parameters sbmlsim adds, the one
  `sbmlsim.model.model_core.compiled_model` compiles);
- `task.json`, the task: the corpus and the model as a measurement names
  them, the SBML with its sha256, the options the engine compiles it with
  (`OPTIMIZE`, `JACOBIAN`, and the analytic parameter Jacobian the bindings
  compile by default), how every phase is measured (`measure`), the
  simulation as a measurement records it, the output times, the selections,
  the states of the absolute tolerance vector and, per simulation, the
  settings of the integrator and the request of `simulation/1` sbmlsim sends
  to the engine for it.

A task has two simulations, the ones of the Python benchmark of a model:
`timed`, at the settings of a run (`Simulator()`), which every path times,
and `agreement`, at the tolerances the engines agree at (atol 1e-12, rtol
1e-10, `benchmark.TIGHT`), whose output the equivalence check compares
across the engines. The request of a simulation is the one sbmlsim builds
for it (`simulation_plan`, then the request of the plan); a task is only
written when that request, simulated on the engine of the bindings, gives the
output of `Simulator.simulate` of the same simulation bit for bit, so the
request is the simulation the Python path runs.

The task carries the sha256 of its content (`task_sha256`, the canonical JSON
of every field but `sha256`, which includes the sha256 of its SBML); every
measurement of a path records it, so the check proves that the paths
measured the same simulation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends, benchmark
from sbmlsim_compare import measurement as m

logger = logging.getLogger(__name__)

#: the version of a task
TASK_SCHEMA: Final = "nativetask/1"

#: the file of a task in its directory
TASK_FILE: Final = "task.json"

#: the file of the SBML of a task in its directory
SBML_FILE: Final = "model.xml"

#: the file of the SBML the Python path of roadrunner compiles, in the
#: directory of a task
ROADRUNNER_SBML_FILE: Final = "roadrunner.xml"

#: the file which lists the tasks of a directory and the models without one
INDEX_FILE: Final = "tasks.json"

#: the simulation every path times, at the settings of a run
TIMED: Final = "timed"

#: the simulation whose output the engines are compared on
AGREEMENT: Final = "agreement"

#: the settings of the integrator of every simulation of a task: a run's
#: (the defaults of `Simulator`) and the ones the engines agree at
SETTINGS: Final[dict[str, dict[str, Any]]] = {
    TIMED: {},
    AGREEMENT: dict(benchmark.TIGHT),
}


@dataclass(frozen=True)
class Measure:
    """How every phase of a task is measured, the method of the Python benchmark.

    Attributes:
        repetitions: the timed calls of a round.
        warmups: the untimed calls before them, of a simulation.
        rounds: the rounds, whose median is the timing of the phase.
    """

    repetitions: int = benchmark.REPETITIONS
    warmups: int = benchmark.WARMUPS
    rounds: int = benchmark.ROUNDS


#: the measurement of a model of BioModels, hundreds of which the run
#: measures: fewer calls than the models of the benchmark
BIOMODELS_MEASURE: Final = Measure(
    repetitions=5, warmups=1, rounds=benchmark.MIN_ROUNDS
)


@dataclass(frozen=True)
class NativeModel:
    """A model of the native benchmark and the simulation which is measured.

    Attributes:
        id: the id of the model in its corpus.
        source: the SBML file of the model.
        root: the root of the corpus, which the file of the model is named
            relative to, `None` for a packaged model of sbmlsim.
        simulation: the simulation of sbmlsim.
        selections: the selections, `None` for the default selections of
            the model.
        measure: how its phases are measured.
        tags: the tags of the model in its corpus.
    """

    id: str
    source: Path
    root: Path | None
    simulation: Any
    selections: tuple[str, ...] | None = None
    measure: Measure = field(default_factory=Measure)
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ModelSet:
    """A set of models of the native benchmark.

    Attributes:
        corpus: the corpus its measurements name.
        version: gets the pinned version of the corpus.
        models: gets the models, a selection of ids or all.
    """

    corpus: str
    version: Callable[[], str]
    models: Callable[[Sequence[str] | None], list[NativeModel]]


def _of_benchmark(
    name: str,
    model: benchmark.ModelBenchmark,
    root: Path | None,
    tags: Iterable[str] = (),
) -> NativeModel:
    """Get a model of a catalogue of the Python benchmark as a model of the native one."""
    return NativeModel(
        id=name,
        source=Path(model.source),
        root=root,
        simulation=model.simulation,
        measure=Measure(
            repetitions=model.repetitions or benchmark.REPETITIONS,
            warmups=benchmark.WARMUPS if model.warmups is None else model.warmups,
            rounds=model.rounds or benchmark.ROUNDS,
        ),
        tags=tuple(tags),
    )


def benchmark_models(ids: Sequence[str] | None = None) -> list[NativeModel]:
    """Get the models of the Python benchmark (`benchmark.MODELS`), a selection or all.

    Raises:
        ValueError: for a name which is no model of the benchmark.
    """
    names = list(ids or benchmark.MODELS)
    unknown = [n for n in names if n not in benchmark.MODELS]
    if unknown:
        raise ValueError(
            f"No models of the benchmark: {', '.join(unknown)}; the models are "
            f"{', '.join(benchmark.MODELS)}"
        )
    root = benchmark.BENCHMARK_MODELS.parent.parent
    return [
        _of_benchmark(
            name,
            benchmark.MODELS[name],
            # a packaged model of sbmlsim has no root, though a virtual
            # environment of the repository puts it under the repository
            root
            if Path(benchmark.MODELS[name].source).resolve().is_relative_to(root)
            and benchmark.packaged_source(benchmark.MODELS[name].source) is None
            else None,
        )
        for name in names
    ]


def complex_models(ids: Sequence[str] | None = None) -> list[NativeModel]:
    """Get the models of the complex-models catalogue (`complex_models.catalogue`)."""
    from sbmlsim_compare.corpora import complex_models

    found = list(complex_models.models(complex_models.fetch(), ids))
    catalogue = complex_models.catalogue(found)
    by_key = {model.key: model for model in found}
    return [
        _of_benchmark(
            key,
            model,
            by_key[key].root,
            by_key[key].runs[0].tags,
        )
        for key, model in catalogue.items()
    ]


def biomodels(ids: Sequence[str] | None = None) -> list[NativeModel]:
    """Get the usable entries of BioModels, the time course of their SED-ML."""
    from sbmlsim_compare.corpora import biomodels as b

    models = []
    for model in b.entries(b.fetch(), ids):
        run = model.runs[0]
        models.append(
            NativeModel(
                id=model.key,
                source=model.source,
                root=model.root,
                # The explicit grid is part of the persisted task fingerprint.
                simulation=run.simulation(explicit_times=True),
                selections=run.selections,
                measure=BIOMODELS_MEASURE,
                tags=run.tags,
            )
        )
    return models


#: the corpus of the dosed simulations of the models of the benchmark
DOSING: Final = "dosing"

#: its version, raised when one of its simulations changes
DOSING_VERSION: Final = "1"


#: the selections of a dosed simulation of a model of the benchmark: the dose,
#: the venous concentrations and the excretion which show it, and of HCTZ the
#: electrolytes of its steady state
DOSING_SELECTIONS: Final[dict[str, tuple[str, ...]]] = {
    "hctz": (
        "time",
        "PODOSE_hctz",
        "[Cve_hctz]",
        "[Aurine_hctz]",
        "[Afeces_hctz]",
        "[na]",
        "[cl]",
        "ECF",
    ),
    "midazolam": (
        "time",
        "PODOSE_mid",
        "[Cve_mid]",
        "[Cve_mid1oh]",
        "[Aurine_mid]",
        "[Aurine_mid1oh]",
        "[GU__mid]",
        "[LI__mid]",
    ),
}


def _dosing() -> dict[str, tuple[str, Any]]:
    """Get the dosed simulations: their model of the benchmark and simulation."""
    from sbmlsim.simulation import Change, Simulation, SteadyState

    return {
        # an oral dose repeated twice, the changes at absolute times
        "hctz_repeated": (
            "hctz",
            Simulation(
                end=24 * 60,
                steps=100,
                preinit_changes={"PODOSE_hctz": 25.0},
                changes=[Change([480.0, 960.0], {"PODOSE_hctz": 25.0})],
            ),
        ),
        # the steady state of the electrolytes before an oral dose at the start
        "hctz_steady_state": (
            "hctz",
            Simulation(
                end=24 * 60,
                steps=100,
                presimulation=SteadyState(),
                changes=[Change([0.0], {"PODOSE_hctz": 25.0})],
            ),
        ),
        # an oral dose every six hours
        "midazolam_repeated": (
            "midazolam",
            Simulation(
                end=24 * 60,
                steps=100,
                preinit_changes={"PODOSE_mid": 10.0},
                changes=[Change([360.0, 720.0, 1080.0], {"PODOSE_mid": 10.0})],
            ),
        ),
    }


def dosing_models(ids: Sequence[str] | None = None) -> list[NativeModel]:
    """Get the dosed simulations of the models of the benchmark, a selection or all.

    The simulations of the benchmark dose before the initialization; these
    dose at absolute times during a simulation and after a steady state, the
    changes and the presimulation of the segment plan of a task.

    Raises:
        ValueError: for an id which is no dosed simulation.
    """
    every = _dosing()
    names = list(ids or every)
    unknown = [n for n in names if n not in every]
    if unknown:
        raise ValueError(
            f"No dosed simulations: {', '.join(unknown)}; they are {', '.join(every)}"
        )
    found = []
    for name in names:
        base, simulation = every[name]
        model = benchmark_models([base])[0]
        found.append(
            replace(
                model,
                id=name,
                simulation=simulation,
                selections=DOSING_SELECTIONS[base],
                tags=(f"model:{base}",),
            )
        )
    return found


def _complex_version() -> str:
    from sbmlsim_compare.corpora import complex_models

    return complex_models.version()


def _biomodels_version() -> str:
    from sbmlsim_compare.corpora import biomodels as b

    return b.version()


#: the model sets by the names of their corpora
MODEL_SETS: Final[dict[str, ModelSet]] = {
    benchmark.CORPUS: ModelSet(
        benchmark.CORPUS, lambda: benchmark.CORPUS_VERSION, benchmark_models
    ),
    DOSING: ModelSet(DOSING, lambda: DOSING_VERSION, dosing_models),
    "complex-models": ModelSet("complex-models", _complex_version, complex_models),
    "biomodels": ModelSet("biomodels", _biomodels_version, biomodels),
}


def model_set(corpus: str) -> ModelSet:
    """Get a model set by the name of its corpus.

    Raises:
        ValueError: for a corpus which is no model set.
    """
    if corpus not in MODEL_SETS:
        raise ValueError(
            f"No model set '{corpus}', the model sets are {', '.join(MODEL_SETS)}"
        )
    return MODEL_SETS[corpus]


def canonical_json(content: Any) -> bytes:
    """Get the canonical JSON of a value: sorted keys, no whitespace, ASCII."""
    return json.dumps(
        content, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")


def task_sha256(task: Mapping[str, Any]) -> str:
    """Get the sha256 of a task: of the canonical JSON of every field but `sha256`."""
    content = {key: value for key, value in task.items() if key != "sha256"}
    return hashlib.sha256(canonical_json(content)).hexdigest()


def task_directory(corpus: str, model_id: str) -> Path:
    """Get the directory of a task relative to the directory of the tasks."""
    parts = [p for p in model_id.split("/") if p not in ("", ".", "..")]
    return Path(corpus, *parts)


def source_file(source: str) -> Path:
    """Get the file of the model of a task by the name its measurement gives it.

    A packaged model of sbmlsim, `sbmlsim/resources/models/<file>` (see
    `benchmark.packaged_source`), is the file of the installed package; any
    other name is the path as it is, relative to the working directory.
    """
    prefix = "sbmlsim/resources/models/"
    if source.startswith(prefix):
        return benchmark.PACKAGED_MODELS / source.removeprefix(prefix)
    return Path(source)


def _source(model: NativeModel) -> str:
    """Get the file of a model as a measurement names it, relative to its corpus.

    A packaged model of sbmlsim, which has no root, by its name in the
    package, wherever it is installed, see `benchmark.packaged_source`.
    """
    path = Path(model.source).resolve()
    if model.root is not None and path.is_relative_to(Path(model.root).resolve()):
        return str(path.relative_to(Path(model.root).resolve()))
    return benchmark.packaged_source(path) or f"sbmlsim/resources/models/{path.name}"


def _simulation_record(model: NativeModel, times: Sequence[float]) -> dict[str, Any]:
    """Get the simulation of a task as a measurement records it."""
    simulation = model.simulation
    record: dict[str, Any] = {
        "kind": "timecourse",
        "start": float(simulation.start),
        "end": float(simulation.end),
        "steps": simulation.steps,
        "times": [float(t) for t in times],
        "tolerances": {
            "absolute": benchmark.TIGHT["absolute_tolerance"],
            "relative": benchmark.TIGHT["relative_tolerance"],
        },
        "changes": [change.to_dict() for change in simulation.changes],
    }
    if simulation.preinit_changes:
        record["changes"] = [
            {"preinit": {k: float(v) for k, v in simulation.preinit_changes.items()}},
            *record["changes"],
        ]
    return record


@dataclass(frozen=True)
class Simulated:
    """A simulation of a task: its request and the output of the Python path.

    Attributes:
        settings: the settings of the integrator of the request.
        request: the request of `simulation/1`.
        columns: the columns of the output.
        values: the output of `Simulator.simulate`.
    """

    settings: dict[str, Any]
    request: dict[str, Any]
    columns: tuple[str, ...]
    values: np.ndarray
    stats: dict[str, int | float]


class RequestMismatch(RuntimeError):
    """The request of a simulation does not give the output of the Python path."""


def simulate(
    model: NativeModel,
    settings: Mapping[str, Any],
    *,
    parameter_jacobian: bool = False,
    engine: benchmark.Engine = benchmark.Engine.CORE,
) -> tuple[Any, Simulated]:
    """Simulate a model on the Python path and get the request of the simulation.

    The model is loaded in the engine core and simulated with
    `Simulator.simulate` at the settings, which applies them to the model;
    the request is the one sbmlsim builds for the plan of the simulation
    against the model (`simulation_plan`, `executor_core.request_of`) with
    the columns of the output, and it is simulated once more on an instance
    of the compiled model of the bindings.

    Args:
        model: the model.
        settings: the settings of the integrator, by the names of sbmlsim.
        parameter_jacobian: generate native parameter derivatives for this task.
        engine: the engine core on its model backend, the native C model of
            the task by default, the JIT (`Engine.CORE_JIT`) for its row.

    Returns:
        The loaded model and the simulation.

    Raises:
        RequestMismatch: if the request does not give the output of
            `Simulator.simulate` bit for bit.
        UnsupportedModelError: for a model the engine refuses.
    """
    from sbmlsim.simulator import executor_core
    from sbmlsim.simulator.plans import simulation_plan

    loaded = benchmark.load_model(
        Path(model.source), engine, parameter_jacobian=parameter_jacobian
    )
    backends.native_build(loaded.planning_model(), benchmark.backend_of(engine))
    if model.selections is not None:
        loaded.set_selections(list(model.selections))
    result = benchmark.simulator(engine, **settings).simulate(loaded, model.simulation)
    stats = loaded.instance().stats()
    plan = simulation_plan(loaded, model.simulation)
    request = executor_core.request_of(plan, loaded, list(result.columns))
    output = loaded.planning_model().instance().simulate(request)
    values = np.asarray(output.values)
    if tuple(output.columns) != tuple(result.columns) or not _same_bits(
        values, np.asarray(result.values)
    ):
        raise RequestMismatch(
            f"The request of the model '{model.id}' does not give the output of "
            "Simulator.simulate bit for bit."
        )
    return loaded, Simulated(
        settings=dict(request["settings"]),
        request=request,
        columns=tuple(result.columns),
        values=np.asarray(result.values),
        stats=stats,
    )


def _same_bits(a: np.ndarray, b: np.ndarray) -> bool:
    """Get whether two arrays of float64 are equal bit for bit."""
    a = np.ascontiguousarray(a, dtype=np.float64)
    b = np.ascontiguousarray(b, dtype=np.float64)
    return a.shape == b.shape and a.tobytes() == b.tobytes()


@dataclass(frozen=True)
class Roadrunner:
    """The Python path of roadrunner on a task, which the C++ path measures again.

    Attributes:
        block: the part `roadrunner` of the task: the SBML roadrunner
            compiles, the optimization level of its JIT, the selections, the
            segment plan (`segments`), the reason the C++ harness does not
            simulate it, and per simulation the settings of CVODE as the
            Python path set them.
        sbml: the SBML roadrunner compiles, `None` for a model it refuses.
        outputs: the output of every simulation by its name, the columns and
            the values, of `Simulator.simulate` of sbmlsim-compare.
        model: the model of roadrunner, `None` for one it refuses.
        error: why the Python path of roadrunner did not simulate the task.
    """

    block: dict[str, Any]
    sbml: str | None
    outputs: dict[str, tuple[tuple[str, ...], np.ndarray]]
    model: Any
    error: str | None


def _setting(value: Any) -> Any:
    """Get a setting of CVODE of roadrunner as JSON: a bool, a number, a text or a list."""
    if isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value)
    if hasattr(value, "__iter__"):
        return [float(v) for v in value]
    return float(value)


def _roadrunner(model: NativeModel, selections: Sequence[str]) -> Roadrunner:
    """Simulate a model on the Python path of roadrunner and describe what it did.

    The model is loaded in roadrunner by sbmlsim-compare and simulated with
    the selections of the task, at the settings of every simulation of the
    task; the settings of CVODE are read back from roadrunner after each,
    and the plan of the simulation is written as its segment plan
    (`segments.segment_plan`), or the reason the C++ harness does not
    execute it.

    Args:
        model: the model.
        selections: the selections of the task.

    Returns:
        What the Python path of roadrunner did.
    """
    from sbmlsim_compare.native import segments

    block: dict[str, Any] = {
        "sbml": None,
        "jit_optimization": None,
        "selections": list(selections),
        "segments": None,
        "unsupported": None,
        "simulations": {},
    }
    try:
        loaded = benchmark.load_model(Path(model.source), benchmark.Engine.ROADRUNNER)
        loaded.set_selections(list(selections))
    except Exception as err:  # the refusal of roadrunner is the measurement
        message = f"{type(err).__name__}: {err}"
        block["unsupported"] = f"roadrunner does not load the model: {message}"
        return Roadrunner(block, None, {}, None, message)
    # the level the Python path compiled the model at, which the C++ path
    # compiles it at (`resolve_jit_optimization`, `SBMLSIM_JIT_OPTIMIZATION`)
    block["jit_optimization"] = str(loaded.jit_optimization)
    block["sbml"] = {
        "file": ROADRUNNER_SBML_FILE,
        "sha256": hashlib.sha256(loaded.loaded_sbml.encode("utf-8")).hexdigest(),
    }
    found: dict[str, tuple[tuple[str, ...], np.ndarray]] = {}
    error = None
    for name, settings in SETTINGS.items():
        simulator = benchmark.simulator(benchmark.Engine.ROADRUNNER, **settings)
        try:
            result = simulator.simulate(loaded, model.simulation)
        except Exception as err:  # a failure of the simulation is the measurement
            error = f"The simulation '{name}' failed: {type(err).__name__}: {err}"
            break
        found[name] = (tuple(result.columns), np.asarray(result.values))
        integrator = loaded.r_loaded.getIntegrator()
        block["simulations"][name] = {
            "settings": {
                key: _setting(integrator.getValue(key))
                for key in integrator.getSettings()
            }
        }
        if name == TIMED:
            try:
                block["segments"] = segments.segment_plan(
                    loaded, simulator.compile(loaded, model.simulation)
                )
            except segments.Unsupported as err:
                block["unsupported"] = str(err)
    if error is not None and block["unsupported"] is None:
        block["unsupported"] = f"the Python path of roadrunner failed: {error}"
    return Roadrunner(block, loaded.loaded_sbml, found, loaded, error)


@dataclass(frozen=True)
class Built:
    """The task of a model and what the Python path simulated to build it.

    Attributes:
        task: the task, with its sha256.
        sbml: the SBML it compiles.
        simulated: the simulations of the task by their names.
        model: the model of the timed simulation, loaded in the engine core
            with the settings of the run.
        roadrunner: the Python path of roadrunner on the task.
    """

    task: dict[str, Any]
    sbml: str
    simulated: dict[str, Simulated]
    model: Any
    roadrunner: Roadrunner


def build_task(
    model: NativeModel,
    corpus: str,
    corpus_version: str,
    *,
    parameter_jacobian: bool = False,
) -> Built:
    """Build the task of a model.

    Args:
        model: the model.
        corpus: its corpus.
        corpus_version: the pinned version of the corpus.
        parameter_jacobian: generate native parameter derivatives for this task.

    Returns:
        The task and what was simulated to build it.

    Raises:
        RequestMismatch: if a request does not give the output of the Python
            path, see `simulate`.
        UnsupportedModelError: for a model the engine refuses.
    """
    from sbmlsim.model.model_core import JACOBIAN, OPTIMIZE

    simulated: dict[str, Simulated] = {}
    records: dict[str, dict[str, Any]] = {}
    timed_model: Any = None
    for name, settings in SETTINGS.items():
        loaded, simulated[name] = simulate(
            model, settings, parameter_jacobian=parameter_jacobian
        )
        if name == TIMED:
            timed_model = loaded
        record = {
            key: value
            for key, value in simulated[name].settings.items()
            if key != "absolute_tolerance"
        }
        tolerance = simulated[name].settings["absolute_tolerance"]
        record["absolute_tolerance"] = list(tolerance["per_state"])
        records[name] = {"settings": record, "request": simulated[name].request}
    timed = simulated[TIMED]
    sbml = timed_model.engine_sbml()
    times = [float(t) for t in timed.request["output"]["times"]]
    directory = task_directory(corpus, model.id)
    task: dict[str, Any] = {
        "schema": TASK_SCHEMA,
        "file": str(directory / TASK_FILE),
        "corpus": {"name": corpus, "version": corpus_version},
        "model": {
            "id": model.id,
            "source": _source(model),
            "sha256": m.file_sha256(Path(model.source)),
            "tags": sorted(model.tags),
        },
        "sbml": {
            "file": SBML_FILE,
            "sha256": hashlib.sha256(sbml.encode("utf-8")).hexdigest(),
        },
        # Both language paths compile exactly the recorded options.
        "compile": {
            "optimize": bool(OPTIMIZE),
            "jacobian": str(JACOBIAN),
            "parameter_jacobian": parameter_jacobian,
        },
        "measure": {
            "repetitions": model.measure.repetitions,
            "warmups": model.measure.warmups,
            "rounds": model.measure.rounds,
        },
        "simulation": _simulation_record(model, times),
        "times": times,
        "selections": list(timed.columns),
        # for information: neither native path reads `preinit` and `states`
        # (the requests carry them, the C++ path reads its `roadrunner` block)
        "preinit": [[str(k), float(v)] for k, v in timed.request["preinit"]],
        "states": list(timed_model.state_ids()),
        "simulations": records,
    }
    roadrunner = _roadrunner(model, timed.columns)
    task["roadrunner"] = roadrunner.block
    task["sha256"] = task_sha256(task)
    return Built(
        task=task,
        sbml=sbml,
        simulated=simulated,
        model=timed_model,
        roadrunner=roadrunner,
    )


def write_task(
    task: Mapping[str, Any], sbml: str, out: Path, roadrunner_sbml: str | None = None
) -> Path:
    """Write a task and its SBMLs into the directory of the tasks.

    Returns:
        The file of the task.
    """
    path = Path(out) / task["file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    (path.parent / task["sbml"]["file"]).write_text(sbml, encoding="utf-8")
    if roadrunner_sbml is not None:
        (path.parent / ROADRUNNER_SBML_FILE).write_text(
            roadrunner_sbml, encoding="utf-8"
        )
    path.write_text(json.dumps(task, indent=1) + "\n", encoding="utf-8")
    return path


def write_tasks(
    corpus: str, out: Path, ids: Sequence[str] | None = None, *, min_rounds: int = 1
) -> dict[str, Any]:
    """Write the tasks of a model set into a directory.

    A model whose task cannot be built (the engine refuses it, or its request
    does not give the output of the Python path) has no task and is listed in
    the index with the reason.

    Args:
        corpus: the model set, see `MODEL_SETS`.
        out: the directory of the tasks.
        ids: the models, all without.
        min_rounds: minimum warm rounds after applying model settings.

    Returns:
        The index, also written as `tasks.json` of the directory: the corpus,
        its version, the files of the tasks, the models without one and
        whether every model of the set was asked for (`complete`), so a
        baseline of a complete run drops a model which left the set.
    """
    if min_rounds < 1:
        raise ValueError("min_rounds must be positive")
    chosen = model_set(corpus)
    version = chosen.version()
    written: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    for model in chosen.models(ids):
        try:
            if model.measure.rounds < min_rounds:
                model = replace(
                    model, measure=replace(model.measure, rounds=min_rounds)
                )
            built = build_task(model, corpus, version)
        except Exception as err:  # every failure of a model is listed, not raised
            logger.warning("no task of the model '%s': %s", model.id, err)
            skipped.append({"id": model.id, "message": f"{type(err).__name__}: {err}"})
            continue
        task = built.task
        write_task(task, built.sbml, out, built.roadrunner.sbml)
        written.append({"id": model.id, "file": task["file"], "sha256": task["sha256"]})
    index = {
        "schema": TASK_SCHEMA,
        "corpus": {"name": corpus, "version": version},
        "tasks": written,
        "skipped": skipped,
        "complete": ids is None,
    }
    index_path = Path(out) / corpus / INDEX_FILE
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    return index


class TaskError(ValueError):
    """A task which is not the task it names."""


def read_task(path: Path) -> dict[str, Any]:
    """Read a task and check its version, its sha256 and the sha256 of its SBML.

    Raises:
        TaskError: for a task of another version, one whose content is not
            the one of its sha256, or whose SBML is not the one it names.
    """
    task = json.loads(Path(path).read_text(encoding="utf-8"))
    if task.get("schema") != TASK_SCHEMA:
        raise TaskError(
            f"{path}: the task is '{task.get('schema')}', not {TASK_SCHEMA}"
        )
    if task_sha256(task) != task.get("sha256"):
        raise TaskError(f"{path}: the content of the task is not the one of its sha256")
    for named in (task["sbml"], (task.get("roadrunner") or {}).get("sbml")):
        if not named:
            continue
        sbml = Path(path).parent / named["file"]
        if m.file_sha256(sbml) != named["sha256"]:
            raise TaskError(f"{sbml}: the SBML is not the one the task names")
    return task


def task_files(directory: Path) -> list[Path]:
    """Get every task below a directory, in the order of their paths."""
    return sorted(Path(directory).rglob(TASK_FILE))
