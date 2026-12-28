"""The two paths of AMICI of the native benchmark: through sbmlsim-compare and in C++.

The Python path of AMICI simulates a task as the Python benchmark simulates
its model in AMICI, `Simulator.simulate` of sbmlsim-compare with the executor
of AMICI, and measures `load` (`load_model` in AMICI, which imports the model
compiled into the cache) and `simulate` (the timed simulation of the task, the
whole path: the plan, the executor of AMICI and the result).

The C++ path runs what the AMICI library computed for that simulation without
python: one simulation of the Python path is recorded call for call
(`record`), every call into AMICI in its order with every number it set, and
written as its replay (`amicireplay/1`):

- `simulate`: a new solver of the model with the relative and the absolute
  tolerance, the most steps and the largest step of the solver the Python path
  integrated with, the free parameters, the start time, the initial state and
  the output times of the model, read back from AMICI right before it
  integrated, then `run_simulation` (`AmiciSBMLModel.prepare` and
  `run_simulation` of the executor of AMICI);
- `initial_state`: the free parameters, the start time 0 and no initial state
  of its own, then `get_initial_state` (`AmiciSBMLModel._start`).

`sbmlsim-compare-amici` (`native/amici`) is built per model against the static
library of the model which the extension of the Python path links and the
library of AMICI of the installed package (`build_harness`), so both paths
run the same object code, and replays the calls (`run`): `load` is the
creation of the model (`get_model` of the generated code), `simulate` the
replay of every call of the timed simulation. Both paths record the output of
every call as the output `timed` (the time, the call and the states and the
expressions of AMICI of every row, `output_columns`), which the equivalence
check compares bit for bit, so the C++ path is proven to compute what the
Python path computed; the difference of their times is what the layer of
python around AMICI costs, sbmlsim-compare's executor and the bindings of
AMICI.

The replay of a task is written beside the measurement of its Python path
(`replay_file`, `<out>/<corpus>/amici/python/<model id>.replay`), and the
output of the harness beside it (`.result`), removed once it is read.
"""

from __future__ import annotations

import hashlib
import importlib
import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends, benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import outputs, tasks

logger = logging.getLogger(__name__)

#: the version of a replay
REPLAY_SCHEMA: Final = "amicireplay/2"

#: the version of the result of the harness
RESULT_SCHEMA: Final = "amicireplay-result/2"

#: the name of the harness
HARNESS: Final = "sbmlsim-compare-amici"

#: the variable which names the source of the harness, `native/amici` of the
#: checkout of the package without
SOURCE_VARIABLE: Final = "SBMLSIM_COMPARE_AMICI_SOURCE"


@dataclass
class Call:
    """A call of the Python path into AMICI and what it gave.

    Attributes:
        kind: `simulate` or `initial_state`.
        parameters: the free parameters.
        t0: the start time of a simulation.
        initial_state: the initial state of a simulation.
        timepoints: the output times of a simulation.
        solver: the relative and the absolute tolerance, the most steps and
            the largest step of the solver of a simulation.
        status: the status AMICI returned.
        rows: the rows it gave, the time, the states and the expressions of
            AMICI of each (no expressions for `initial_state`).
    """

    kind: str
    parameters: list[float]
    t0: float = 0.0
    initial_state: list[float] = field(default_factory=list)
    timepoints: list[float] = field(default_factory=list)
    solver: tuple[float, float, int, float] = (0.0, 0.0, 0, 0.0)
    status: int = 0
    rows: np.ndarray = field(default_factory=lambda: np.zeros((0, 0)))


@contextmanager
def recording(calls: list[Call]) -> Generator[None]:
    """Record every call of the Python path into AMICI while the context lasts.

    The function `run_simulation` of the model of AMICI and of the executor
    (which takes it when a simulation starts) is replaced by one which reads
    the model and the solver back from AMICI before it integrates, and
    `AmiciSBMLModel._start` by one which notes its parameters and the initial
    state it gave.
    """
    from sbmlsim_compare.model import model_amici
    from sbmlsim_compare.simulator import executor_amici

    original = model_amici.run_simulation
    start = model_amici.AmiciSBMLModel._start

    def recorded() -> Callable[[Any, Any], Any]:
        run = original()

        def call(amodel: Any, solver: Any) -> Any:
            noted = Call(
                kind="simulate",
                parameters=[float(v) for v in amodel.get_free_parameters()],
                t0=float(amodel.t0()),
                initial_state=[float(v) for v in amodel.get_initial_state()],
                timepoints=[float(v) for v in amodel.get_timepoints()],
                solver=(
                    float(solver.get_relative_tolerance()),
                    float(solver.get_absolute_tolerance()),
                    int(solver.get_max_steps()),
                    float(solver.get_max_step_size()),
                ),
            )
            rdata = run(amodel, solver)
            nt = len(noted.timepoints)
            x = model_amici.result_field(rdata, "x", (nt, amodel.nx_rdata))
            w = model_amici.result_field(rdata, "w", (nt, amodel.nw))
            ts = model_amici.result_field(rdata, "ts", (nt, 1))
            noted.status = int(rdata.status)
            noted.rows = np.hstack([ts, x, w])
            calls.append(noted)
            return rdata

        return call

    def started(self: Any, parameters: np.ndarray) -> None:
        start(self, parameters)
        calls.append(
            Call(
                kind="initial_state",
                parameters=[float(v) for v in parameters],
                rows=np.concatenate([[0.0], self._x]).reshape(1, -1),
            )
        )

    model_amici.run_simulation = recorded  # ty: ignore[invalid-assignment]
    executor_amici.run_simulation = recorded  # ty: ignore[invalid-assignment]
    model_amici.AmiciSBMLModel._start = started
    try:
        yield
    finally:
        model_amici.run_simulation = original
        executor_amici.run_simulation = original
        model_amici.AmiciSBMLModel._start = start


def output_columns(
    state_ids: Sequence[str], expression_ids: Sequence[str]
) -> list[str]:
    """Get the columns of the output of the calls: the time, the call, the states and the expressions of AMICI."""
    return [
        "time",
        "call",
        *(f"x:{sid}" for sid in state_ids),
        *(f"w:{eid}" for eid in expression_ids),
    ]


def output_values(
    rows_of_calls: Sequence[np.ndarray], states: int, expressions: int
) -> np.ndarray:
    """Get the rows of the output of the calls, a row per row of a call; `NaN` for the expressions of an initial state.

    Args:
        rows_of_calls: the rows of every call, the time, the states and the
            expressions of each (the time and the states of an initial state).
        states: the states of AMICI.
        expressions: the expressions of AMICI.
    """
    width = 2 + states + expressions
    blocks = []
    for k, rows in enumerate(rows_of_calls):
        block = np.full((rows.shape[0], width), np.nan)
        block[:, 0] = rows[:, 0]
        block[:, 1] = float(k)
        block[:, 2 : 1 + rows.shape[1]] = rows[:, 1:]
        blocks.append(block)
    return np.vstack(blocks) if blocks else np.zeros((0, width))


def replay_text(phases: Mapping[str, Sequence[Call]], measure: dict[str, Any]) -> str:
    """Get the replay of the calls of every simulation, each number a hexadecimal float.

    Args:
        phases: the calls of every simulation by its name, the timed one
            first (`tasks.TIMED`) and the one of the agreement with the
            engine core after it (`tasks.AGREEMENT`).
        measure: the repetitions, warm ups and rounds of the task.

    Returns:
        The replay.
    """

    def numbers(name: str, values: Sequence[float]) -> str:
        return " ".join([name, str(len(values)), *(float(v).hex() for v in values)])

    lines = [
        REPLAY_SCHEMA,
        f"measure {measure['repetitions']} {measure['warmups']} {measure['rounds']}",
    ]
    for phase, calls in phases.items():
        lines.append(f"phase {phase} {len(calls)}")
        lines += _call_lines(calls, numbers)
    return "\n".join(lines) + "\n"


def _call_lines(
    calls: Sequence[Call], numbers: Callable[[str, Sequence[float]], str]
) -> list[str]:
    """Get the lines of the calls of one simulation."""
    lines: list[str] = []
    for call in calls:
        lines.append(call.kind)
        if call.kind == "simulate":
            rtol, atol, steps, step = call.solver
            lines += [
                f"t0 {float(call.t0).hex()}",
                numbers("p", call.parameters),
                numbers("x0", call.initial_state),
                numbers("ts", call.timepoints),
                f"solver {float(rtol).hex()} {float(atol).hex()} {steps} {float(step).hex()}",
            ]
        else:
            lines.append(numbers("p", call.parameters))
    return lines


@dataclass(frozen=True)
class Result:
    """What the harness measured and computed.

    Attributes:
        timings: the time of every round of `load` and `simulate`.
        phases: the kind, the status and the rows of every call of every
            simulation, by its name (`timed` and `agreement`).
    """

    timings: dict[str, list[float]]
    phases: dict[str, list[tuple[str, int, np.ndarray]]]


def read_result(text: str) -> Result:
    """Read the result of the harness, see `native/amici/src/main.cpp`.

    Raises:
        ValueError: for a result of another version or which ends early.
    """
    lines = iter(text.splitlines())
    schema = next(lines, None)
    if schema != RESULT_SCHEMA:
        raise ValueError(
            f"the result of the harness is '{schema}', not {RESULT_SCHEMA}"
        )
    timings: dict[str, list[float]] = {}
    phases: dict[str, list[tuple[str, int, np.ndarray]]] = {}
    calls: list[tuple[str, int, np.ndarray]] = []
    for line in lines:
        words = line.split()
        if words[0] in ("load", "simulate"):
            timings[words[0]] = [float.fromhex(w) for w in words[1:]]
        elif words[0] == "phase":
            calls = []
            phases[words[1]] = calls
        elif words[0] == "call":
            kind, status, rows, states, expressions = (
                words[1],
                int(words[2]),
                *map(int, words[3:6]),
            )
            values = [
                [float.fromhex(w) for w in next(lines).split()] for _ in range(rows)
            ]
            array = np.array(values, dtype=float).reshape(
                rows, 1 + states + expressions
            )
            calls.append((kind, status, array))
    return Result(timings=timings, phases=phases)


def _ids(amodel: Any) -> tuple[list[str], list[str]]:
    """Get the ids of the states and the expressions of a model of AMICI."""
    return (
        [str(s) for s in amodel.get_state_ids()],
        [str(e) for e in amodel.get_expression_ids()],
    )


def _document(
    task: dict[str, Any],
    model_source: Path | None,
    path: str,
    status: dict[str, Any],
    timings: dict[str, dict[str, Any]],
    output: dict[str, dict[str, Any]] | None,
    version: str | None,
) -> dict[str, Any]:
    """Get a measurement of a path of AMICI on a task, its outputs by simulation."""
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation=task["simulation"],
        engine="amici",
        engine_version=version,
        path=path,
        status=status,
        timings=timings,
        values={key: float(value) for key, value in task["measure"].items()},
        tags=task["model"]["tags"],
        size=None if model_source is None else m.model_size(model_source),
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    if output is not None:
        document["outputs"] = dict(output)
    if path != "python":
        # a native path runs no python
        document["environment"]["python"] = None
    return document


def measure_python(
    task: dict[str, Any],
    model: tasks.NativeModel,
    timed: Callable[..., dict[str, Any]],
) -> tuple[dict[str, Any], str | None]:
    """Measure the Python path of AMICI on a task and record the replay of its simulations.

    Args:
        task: the task.
        model: its model.
        timed: the timing of a function, the one of the other Python paths.

    Returns:
        The measurement (`amici`, `python`), whose outputs are every call of
        the timed simulation and of the simulation of the agreement with the
        engine core, and the replay of the calls of both, `None` for a task
        the Python path did not simulate; the replay is written beside the
        measurement (`replay_file`).
    """
    replay: str | None = None
    source = Path(model.source)
    reason = backends.missing("amici")
    if reason is not None:
        status = m.status(m.UNSUPPORTED, reason, m.UNSUPPORTED)
        return _document(task, source, "python", status, {}, None, None), None
    timings: dict[str, dict[str, Any]] = {}
    output = None
    options: dict[str, str] = {}
    try:
        from sbmlsim_compare.model.model_amici import AmiciSBMLModel

        loaded = benchmark.load_model(source, benchmark.Engine.AMICI)
        if not isinstance(loaded, AmiciSBMLModel):
            raise TypeError(f"The model '{source}' is no model of AMICI.")
        loaded.set_selections(list(task["selections"]))
        simulator = benchmark.simulator(
            benchmark.Engine.AMICI, **tasks.SETTINGS[tasks.TIMED]
        )
        calls: list[Call] = []
        with recording(calls):
            simulator.simulate(loaded, model.simulation)
        failed = [c for c in calls if c.status != 0]
        if failed:
            raise RuntimeError(f"AMICI returned the status {failed[0].status}")
        states, expressions = _ids(loaded.amici_model)
        columns = output_columns(states, expressions)
        output = {
            tasks.TIMED: outputs.encode(
                columns,
                output_values([c.rows for c in calls], len(states), len(expressions)),
            )
        }
        timings["load"] = timed(
            lambda: benchmark.load_model(source, benchmark.Engine.AMICI)
        )
        timings["simulate"] = timed(
            lambda: simulator.simulate(loaded, model.simulation),
            task["measure"]["warmups"],
        )
        # the simulation of the agreement with the engine core, at the tight
        # tolerances: the equivalence check compares it with the core and the
        # dashboard draws no row for a path which has none
        strict = benchmark.simulator(
            benchmark.Engine.AMICI, **tasks.SETTINGS[tasks.AGREEMENT]
        )
        agreement: list[Call] = []
        with recording(agreement):
            strict.simulate(loaded, model.simulation)
        if [c for c in agreement if c.status != 0]:
            raise RuntimeError("AMICI failed the simulation of the agreement")
        output[tasks.AGREEMENT] = outputs.encode(
            columns,
            output_values([c.rows for c in agreement], len(states), len(expressions)),
        )
        replay = replay_text(
            {tasks.TIMED: calls, tasks.AGREEMENT: agreement}, task["measure"]
        ) + notes_text(loaded.directory, task["sha256"], states, expressions)
        status = m.status(m.OK, outcome="ok")
        options = library_options(loaded.directory)
    except Exception as err:  # a failure of the model is its measurement
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        status = m.status(code, f"{type(err).__name__}: {err}", code)
        output = None
        replay = None
    document = _document(task, source, "python", status, timings, output, None)
    document["engine"]["options"] = options
    return document, replay


def replay_file(corpus: str, model_id: str, out: Path) -> Path:
    """Get the file of the replay of a task, beside the measurement of the Python path of AMICI."""
    named = {
        "corpus": {"name": corpus},
        "engine": {"name": "amici"},
        "path": "python",
        "model": {"id": model_id},
    }
    return m.file_of(named, out).with_suffix(REPLAY_SUFFIX)


#: the suffix of a replay
REPLAY_SUFFIX: Final = ".replay"


def harness_source() -> Path:
    """Get the source of the harness: `SBMLSIM_COMPARE_AMICI_SOURCE`, else `native/amici` of the checkout."""
    named = os.environ.get(SOURCE_VARIABLE)
    if named:
        return Path(named)
    return Path(__file__).resolve().parents[3] / "native" / "amici"


def amici_cmake_dir() -> Path:
    """Get the CMake configuration of the library of AMICI of the installed package."""
    package = Path(importlib.import_module("amici").__file__ or "").parent
    return package / "_installation" / "lib" / "cmake" / "Amici"


def build_harness(
    model_directory: Path, build_root: Path, source: Path | None = None
) -> Path:
    """Build the harness of one compiled model, a build per model, kept by the name of its directory.

    Args:
        model_directory: the directory of the model AMICI compiled.
        build_root: the directory of the builds.
        source: the source of the harness, see `harness_source`.

    Returns:
        The harness.

    Raises:
        subprocess.CalledProcessError: if CMake fails.
    """
    source = source or harness_source()
    # a build per model, the source of the harness and the installed AMICI
    build = build_root / f"{model_directory.name}-{_build_key(source)}"
    executable = build / HARNESS
    if executable.is_file():
        return executable
    cmake = shutil.which("cmake") or "cmake"
    env = {
        **os.environ,
        "CFLAGS": "-ffp-contract=off",
        "CXXFLAGS": "-ffp-contract=off",
    }
    subprocess.run(
        [
            cmake,
            "-S",
            str(source),
            "-B",
            str(build),
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DAMICI_MODEL_DIR={model_directory}",
            f"-DAmici_DIR={amici_cmake_dir()}",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    subprocess.run(
        [cmake, "--build", str(build), "--parallel"],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    return executable


def _build_key(source: Path) -> str:
    """Get the key of a build of the harness: the sha256 of its source and the version and place of AMICI, 12 digits.

    The version is the one with the commit of an AMICI installed from its
    repository (`measurement.exact_version`), so two commits of one version
    are two builds.
    """
    digest = hashlib.sha256()
    for file in sorted(
        p for p in source.rglob("*") if p.is_file() and "build" not in p.parts
    ):
        digest.update(file.relative_to(source).as_posix().encode())
        digest.update(file.read_bytes())
    digest.update(f"{m.exact_version('amici')} {amici_cmake_dir()}".encode())
    return digest.hexdigest()[:12]


def library_options(model_directory: Path) -> dict[str, str]:
    """Get the options of a path of AMICI: the sha256 of the static library of the model, which both paths link.

    The equivalence check requires the options of the two paths to be equal
    (`engine.options`), so the C++ path is proven to have linked the library
    of the model the extension of the Python path was built from.
    """
    libraries = sorted((model_directory / "build_model_ext").glob("lib*.a"))
    return {"model_library": m.file_sha256(libraries[0])} if libraries else {}


def measure_cpp(
    task_path: Path, out: Path, build_root: Path, source: Path | None = None
) -> dict[str, Any]:
    """Measure the C++ path of AMICI on a task: build the harness of its model and run its replay.

    A task without a replay, whose Python path of AMICI did not simulate it,
    is a measurement of the status `unsupported`, which the check reports as
    not compared.

    Args:
        task_path: the file of the task.
        out: the directory of the measurements, which holds the replay.
        build_root: the directory of the builds of the harness.
        source: the source of the harness, see `harness_source`.

    Returns:
        The measurement (`amici`, `cpp`).

    Raises:
        TaskError: for a replay of another task.
    """
    task = tasks.read_task(task_path)
    replay = replay_file(task["corpus"]["name"], str(task["model"]["id"]), out)
    version = m.exact_version("amici")
    if not replay.is_file():
        status = m.status(m.UNSUPPORTED, NO_REPLAY, m.UNSUPPORTED)
        return _document(task, None, "cpp", status, {}, None, version)
    noted = read_notes(replay.read_text(encoding="utf-8"))
    if noted.task != task["sha256"]:
        raise tasks.TaskError(
            f"{replay}: the replay is of the task {noted.task}, not {task['sha256']}"
        )
    try:
        harness = build_harness(noted.model, build_root, source)
        result_file = replay.with_suffix(".result")
        subprocess.run(
            [str(harness), str(replay), str(result_file)],
            check=True,
            capture_output=True,
            text=True,
        )
        result = read_result(result_file.read_text(encoding="utf-8"))
        result_file.unlink()
    except subprocess.CalledProcessError as err:
        message = str(err.stderr or err.stdout or err).strip()
        status = m.status(
            m.FAILED, f"the C++ path of AMICI failed: {message}", m.FAILED
        )
        return _document(task, None, "cpp", status, {}, None, version)
    measure = task["measure"]
    timings = {
        "load": m.timing(
            result.timings["load"], calls=measure["repetitions"], warmups=0
        ),
        "simulate": m.timing(
            result.timings["simulate"],
            calls=measure["repetitions"],
            warmups=measure["warmups"],
        ),
    }
    columns = output_columns(noted.states, noted.expressions)
    output = {
        phase: outputs.encode(
            columns,
            output_values(
                [rows for _, _, rows in calls],
                len(noted.states),
                len(noted.expressions),
            ),
        )
        for phase, calls in result.phases.items()
    }
    if tasks.TIMED not in output:
        return _document(
            task,
            None,
            "cpp",
            m.status(m.FAILED, "the harness wrote no timed simulation", m.FAILED),
            {},
            None,
            version,
        )
    document = _document(
        task, None, "cpp", m.status(m.OK, outcome="ok"), timings, output, version
    )
    document["engine"]["options"] = library_options(noted.model)
    return document


#: the message of a C++ measurement of a task without a replay
NO_REPLAY: Final = (
    "the Python path of AMICI did not simulate the task, which has no replay"
)


@dataclass(frozen=True)
class Notes:
    """What a replay notes after its calls for the C++ path.

    Attributes:
        model: the directory of the compiled model.
        task: the sha256 of the task.
        states: the ids of the states of AMICI.
        expressions: the ids of the expressions of AMICI.
    """

    model: Path
    task: str
    states: list[str]
    expressions: list[str]


def notes_text(
    model: Path, task_sha: str, states: Sequence[str], expressions: Sequence[str]
) -> str:
    """Get the notes of a replay, after its calls, which the harness does not read."""
    return (
        f"model {model}\n"
        f"task {task_sha}\n"
        f"states {' '.join(states)}\n"
        f"expressions {' '.join(expressions)}\n"
    )


def read_notes(text: str) -> Notes:
    """Read the notes of a replay, see `notes_text`.

    Raises:
        ValueError: for a replay without its notes.
    """
    found: dict[str, str] = {}
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key in ("model", "task", "states", "expressions"):
            found[key] = value
    if set(found) != {"model", "task", "states", "expressions"}:
        raise ValueError("the replay has no notes of its model, its task and its ids")
    return Notes(
        model=Path(found["model"]),
        task=found["task"],
        states=found["states"].split(),
        expressions=found["expressions"].split(),
    )


def run_cpp(
    directory: Path,
    out: Path,
    build_root: Path,
    ids: Sequence[str] | None = None,
    build_only: bool = False,
) -> list[Path]:
    """Measure every task of a directory on the C++ path of AMICI into measurements.

    Args:
        directory: the directory of the tasks.
        out: the directory of the measurements.
        build_root: the directory of the builds of the harness.
        ids: the models, every task without.
        build_only: build the harness of every task which has a replay and
            measure nothing, e.g. before a run pinned to a few CPUs.

    Returns:
        The measurements written, or the harnesses built.
    """
    written = []
    for path in tasks.task_files(directory):
        task = tasks.read_task(path)
        if ids and task["model"]["id"] not in ids:
            continue
        if build_only:
            replay = replay_file(task["corpus"]["name"], str(task["model"]["id"]), out)
            if replay.is_file():
                notes = read_notes(replay.read_text(encoding="utf-8"))
                written.append(build_harness(notes.model, build_root))
            continue
        written.append(m.write(measure_cpp(path, out, build_root), out))
    return written
