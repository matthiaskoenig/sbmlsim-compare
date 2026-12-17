"""The Python path of the native benchmark: the engine core through sbmlsim, roadrunner and AMICI through sbmlsim-compare.

Every task is simulated as the Python benchmark simulates its models: the
model of the task is built again from its model set (`tasks.MODEL_SETS`) and
its task again, which must be the task of the file (the same sha256), so the
Python path measures the simulation the native paths read; then the phases
are measured with the method of the Python benchmark (the median of rounds,
each the median of its timed calls):

- `compile`: one SBML-to-C generation, native compilation and library load
  in an empty private cache;
- `instantiate`: construct a native engine instance for that loaded library;
- `load`: `load_model` of the model in the engine core, which finds it
  compiled, as `load s` of the Python benchmark;
- `simulate`: `Simulator.simulate` of the timed simulation, the whole path of
  sbmlsim: the plan, the request, the simulation and the result.

The measurement (`path: python`, engine `core`) carries the task and the
output of every simulation of the task, `Simulator.simulate` of it. The JIT of
the engine core, the default of sbmlsim, is measured beside it on the same
task with the same phases (`path: python`, `engine.model_backend`
`native-jit`, the row `python-jit`): its `compile` is the compilation of the
model by the JIT in a fresh runtime, measured in rounds as it is
milliseconds, and its outputs are its own simulations of the task, whose
requests must be the ones of the task. The
Python path of roadrunner, the reference of the C++ path of libroadrunner,
of AMICI, the reference of the C++ path of AMICI (`amici_path`), and of
OpenCOR, the reference of the C++ path of OpenCOR (`opencor_path`), are
measured on the same task, and so is the Python path of COPASI, the
reference of the C++ path of COPASI (`copasi_path`).
"""

from __future__ import annotations

import json
import logging
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sbmlsim_compare import backends, benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import amici_path, copasi_path, opencor_path, outputs, tasks

logger = logging.getLogger(__name__)


def rounds(
    function: Callable[[], object], *, repetitions: int, warmups: int, count: int
) -> list[float]:
    """Get the time of every round of a function, the method of every path.

    A round is `warmups` untimed calls and the median of `repetitions` timed
    calls, as `_turns` of the Python benchmark and `timing::rounds` of the
    Rust path.

    Returns:
        The seconds of every round.
    """
    result = []
    for _ in range(count):
        for _ in range(warmups):
            function()
        times = []
        for _ in range(repetitions):
            start = time.perf_counter()
            function()
            times.append(time.perf_counter() - start)
        result.append(statistics.median(times))
    return result


def _model_of(task: dict[str, Any]) -> tasks.NativeModel:
    """Get the model of a task from its model set."""
    chosen = tasks.model_set(task["corpus"]["name"])
    found = [
        model
        for model in chosen.models([task["model"]["id"]])
        if model.id == task["model"]["id"]
    ]
    if not found:
        raise tasks.TaskError(
            f"The model set '{chosen.corpus}' has no model '{task['model']['id']}'."
        )
    rounds = task["measure"]["rounds"]
    if type(rounds) is not int or rounds < 1:
        raise tasks.TaskError("The sampling round count must be a positive integer.")
    model = found[0]
    return replace(model, measure=replace(model.measure, rounds=rounds))


def measure_task(path: Path) -> tuple[list[dict[str, Any]], Replays]:
    """Measure a task on the Python path, of the engine core, of roadrunner, of COPASI, of AMICI and of OpenCOR.

    The Python paths of AMICI, of OpenCOR and of COPASI record the replay of
    their timed simulation, which their C++ paths run (`amici_path`,
    `opencor_path`, `copasi_path`); without the engine installed its
    measurement is `unsupported`, and a plan whose C++ harness does not
    execute it has no replay and its C++ measurement says so.

    Args:
        path: the file of the task.

    Returns:
        The measurements, of the engine core, of roadrunner, of COPASI, of
        AMICI and of OpenCOR, and the replays of AMICI and of OpenCOR.

    Raises:
        TaskError: for a task which is not the task of its model in the
            installed packages, i.e. another simulation than the one the
            Python path runs.
    """
    task = tasks.read_task(path)
    model = _model_of(task)
    parameter_jacobian = task["compile"]["parameter_jacobian"]
    built = tasks.build_task(
        model,
        task["corpus"]["name"],
        task["corpus"]["version"],
        parameter_jacobian=parameter_jacobian,
    )
    if built.task["sha256"] != task["sha256"]:
        raise tasks.TaskError(
            f"{path}: the task of the model '{model.id}' is {built.task['sha256']} "
            f"in this environment, not {task['sha256']}: write the tasks again."
        )
    config = task["measure"]
    repetitions, warmups, count = (
        config["repetitions"],
        config["warmups"],
        config["rounds"],
    )

    def timed(function: Callable[[], object], warm: int = 0) -> dict[str, Any]:
        return m.timing(
            rounds(function, repetitions=repetitions, warmups=warm, count=count),
            calls=repetitions,
            warmups=warm,
        )

    source = Path(model.source)
    simulator = benchmark.simulator(
        benchmark.Engine.CORE, **tasks.SETTINGS[tasks.TIMED]
    )
    timings: dict[str, dict[str, Any]] = {}
    status = m.status(m.OK, outcome="ok")
    build = None
    try:
        loaded = built.model.planning_model()
        build = backends.native_build(loaded)
        seconds = backends.cold_native_compile(
            built.sbml, build, parameter_jacobian=parameter_jacobian
        )
        timings["compile"] = m.timing([seconds], calls=1, warmups=0)
        timings["instantiate"] = timed(loaded.instance)
        timings["load"] = timed(
            lambda: benchmark.load_model(
                source, benchmark.Engine.CORE, parameter_jacobian=parameter_jacobian
            )
        )
        timings["simulate"] = timed(
            lambda: simulator.simulate(built.model, model.simulation), warmups
        )
    except Exception as err:  # a failure of the model is its measurement
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        status = m.status(code, f"{type(err).__name__}: {err}", code)
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation={
            **task["simulation"],
            "core_stats": {
                phase: result.stats for phase, result in built.simulated.items()
            },
        },
        engine="core",
        native_models={model.id: build} if build else None,
        path="python",
        status=status,
        timings=timings,
        values={key: float(value) for key, value in config.items()},
        tags=task["model"]["tags"],
        size=m.model_size(model.source),
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    document["outputs"] = {
        name: outputs.encode(
            simulated.columns,
            simulated.values,
            outputs.units_of(source, simulated.columns),
        )
        for name, simulated in built.simulated.items()
    }
    jit = _jit_document(task, model, timed)
    amici, replay = amici_path.measure_python(task, model, timed)
    opencor, opencor_replay = opencor_path.measure_python(task, model, timed)
    copasi, copasi_replay = copasi_path.measure_python(task, model, timed)
    return [
        document,
        jit,
        _roadrunner_document(task, model, built.roadrunner, timed),
        copasi,
        amici,
        opencor,
    ], Replays(amici=replay, opencor=opencor_replay, copasi=copasi_replay)


@dataclass(frozen=True)
class Replays:
    """The replays of the Python paths of a task, which the C++ paths run.

    Attributes:
        amici: the replay of AMICI, `None` without one.
        opencor: the replay of OpenCOR with the CellML of its documents,
            `None` without one.
        copasi: the replay of COPASI, `None` for a plan its C++ harness does
            not execute.
    """

    amici: str | None
    opencor: opencor_path.Replay | None
    copasi: copasi_path.Replay | None = None


def _jit_document(
    task: dict[str, Any],
    model: tasks.NativeModel,
    timed: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Measure the JIT of the engine core on a task, the row `python-jit`.

    The phases are the ones of the native C model: `compile`, the JIT of the
    SBML of the task in a fresh runtime, which compiles it again every time
    (milliseconds, so in rounds), `instantiate`, `load`, `load_model` of
    sbmlsim, which finds the model compiled in its process, and `simulate`.
    The outputs and the solver counters are the JIT's own simulations of the
    task; a request other than the task's is a failure of the measurement.
    """
    engine = benchmark.Engine.CORE_JIT
    config = task["measure"]
    parameter_jacobian = task["compile"]["parameter_jacobian"]
    source = Path(model.source)
    timings: dict[str, dict[str, Any]] = {}
    status = m.status(m.OK, outcome="ok")
    simulated: dict[str, tasks.Simulated] = {}
    try:
        loaded_models: dict[str, Any] = {}
        for name, settings in tasks.SETTINGS.items():
            loaded_models[name], simulated[name] = tasks.simulate(
                model, settings, parameter_jacobian=parameter_jacobian, engine=engine
            )
            if (
                json.loads(json.dumps(simulated[name].request))
                != (task["simulations"][name]["request"])
            ):
                raise ValueError(
                    f"The JIT simulates another request of '{name}' than the task."
                )
        loaded_model = loaded_models[tasks.TIMED]
        loaded = loaded_model.planning_model()
        backends.native_build(loaded, m.NATIVE_JIT)
        sbml = loaded_model.engine_sbml()
        timings["compile"] = timed(
            lambda: backends.cold_native_compile(
                sbml,
                None,
                parameter_jacobian=parameter_jacobian,
                backend=m.NATIVE_JIT,
            )
        )
        timings["instantiate"] = timed(loaded.instance)
        timings["load"] = timed(
            lambda: benchmark.load_model(
                source, engine, parameter_jacobian=parameter_jacobian
            )
        )
        simulator = benchmark.simulator(engine, **tasks.SETTINGS[tasks.TIMED])
        timings["simulate"] = timed(
            lambda: simulator.simulate(loaded_model, model.simulation),
            config["warmups"],
        )
    except Exception as err:  # a failure of the model is its measurement
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        status = m.status(code, f"{type(err).__name__}: {err}", code)
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation={
            **task["simulation"],
            "core_stats": {phase: result.stats for phase, result in simulated.items()},
        },
        engine="core",
        model_backend=m.NATIVE_JIT,
        path="python",
        status=status,
        timings=timings,
        values={key: float(value) for key, value in config.items()},
        tags=task["model"]["tags"],
        size=m.model_size(model.source),
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    document["outputs"] = {
        name: outputs.encode(
            result.columns,
            result.values,
            outputs.units_of(source, result.columns),
        )
        for name, result in simulated.items()
    }
    return document


def _roadrunner_document(
    task: dict[str, Any],
    model: tasks.NativeModel,
    roadrunner: tasks.Roadrunner,
    timed: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Measure the Python path of roadrunner on a task, the reference of the C++ path.

    The phases: `load`, `load_model` in roadrunner, which finds the model
    compiled in the cache of roadrunner, and `simulate`, `Simulator.simulate`
    of sbmlsim-compare of the timed simulation, the whole Python path: the
    plan, the executor of roadrunner and the result. The outputs are the ones
    of the task, written when it was built.
    """
    config = task["measure"]
    timings: dict[str, dict[str, Any]] = {}
    if roadrunner.model is None:
        status = m.status(m.UNSUPPORTED, roadrunner.error, m.UNSUPPORTED)
    elif roadrunner.error is not None:
        status = m.status(m.FAILED, roadrunner.error, m.FAILED)
    else:
        status = m.status(m.OK, outcome="ok")
        source = Path(model.source)
        simulator = benchmark.simulator(
            benchmark.Engine.ROADRUNNER, **tasks.SETTINGS[tasks.TIMED]
        )
        try:
            timings["load"] = timed(
                lambda: benchmark.load_model(source, benchmark.Engine.ROADRUNNER)
            )
            timings["simulate"] = timed(
                lambda: simulator.simulate(roadrunner.model, model.simulation),
                config["warmups"],
            )
        except Exception as err:  # a failure of the model is its measurement
            status = m.status(m.FAILED, f"{type(err).__name__}: {err}", m.FAILED)
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation=task["simulation"],
        engine="roadrunner",
        path="python",
        status=status,
        timings=timings,
        values={key: float(value) for key, value in config.items()},
        tags=task["model"]["tags"],
        size=m.model_size(model.source),
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    if roadrunner.model is not None:
        document["engine"]["options"] = {
            "jit_optimization": str(roadrunner.model.jit_optimization)
        }
    document["outputs"] = {
        name: outputs.encode(columns, values, outputs.units_of(model.source, columns))
        for name, (columns, values) in roadrunner.outputs.items()
    }
    return document


@dataclass(frozen=True)
class Run:
    """The Python path of a directory of tasks.

    Attributes:
        written: the measurements written.
        failed: the tasks which could not be measured, with the reason: a task
            which is not the task of its model in this environment, or one
            whose model cannot be built again.
    """

    written: list[Path]
    failed: list[tuple[Path, str]]


def run(directory: Path, out: Path, ids: list[str] | None = None) -> Run:
    """Measure every task of a directory on the Python path into measurements.

    A task which cannot be measured is logged and listed, and the others are
    measured; the equivalence check reports its model as `missing`.

    Args:
        directory: the directory of the tasks.
        out: the directory of the measurements.
        ids: the models, every task without.

    Returns:
        The measurements written and the tasks which failed.
    """
    written: list[Path] = []
    failed: list[tuple[Path, str]] = []
    for path in tasks.task_files(directory):
        try:
            task_id = tasks.read_task(path)["model"]["id"]
            if ids and task_id not in ids:
                continue
            documents, replays = measure_task(path)
        except Exception as err:  # one task does not stop the others
            logger.error("the task %s cannot be measured: %s", path, err)
            failed.append((path, f"{type(err).__name__}: {err}"))
            continue
        written += [m.write(document, out) for document in documents]
        corpus = documents[0]["corpus"]["name"]
        file = amici_path.replay_file(corpus, task_id, out)
        if replays.amici is None:
            file.unlink(missing_ok=True)
        else:
            file.write_text(replays.amici, encoding="utf-8")
        opencor_path.write_replay(
            replays.opencor, opencor_path.replay_file(corpus, task_id, out)
        )
        replay = copasi_path.replay_file(corpus, task_id, out)
        if replays.copasi is None:
            replay.unlink(missing_ok=True)
            replay.with_suffix(copasi_path.SBML_SUFFIX).unlink(missing_ok=True)
        else:
            copasi_path.write_replay(replays.copasi, tasks.read_task(path), out)
    return Run(written=written, failed=failed)
