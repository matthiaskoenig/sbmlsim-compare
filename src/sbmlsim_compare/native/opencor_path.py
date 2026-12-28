"""The two paths of OpenCOR of the native benchmark: through sbmlsim-compare and in C++.

The Python path of OpenCOR simulates a task as the Python benchmark simulates
its model in OpenCOR, `Simulator.simulate` of sbmlsim-compare with the
executor of OpenCOR, and measures `load` (`load_model` in OpenCOR: the
conversion of the SBML to CellML by sbml2cellml and the load of the CellML in
libOpenCOR), its two steps `convert` and `instantiate` (the load of the CellML
in libOpenCOR and its instantiation, which compiles the model), and
`simulate` (the timed simulation of the task, the whole path: the plan, the
executor of OpenCOR, every run of libOpenCOR and the result).

The C++ path runs what libOpenCOR computed for that simulation without
python, on the C++ library of the release of libOpenCOR the Python path runs
(`native/opencor`): one simulation of the Python path is recorded run for run
(`recording`), every call of `model_opencor.run_document` with the document it
ran, its changes as the text libOpenCOR read, its times and the settings of
CVODE, and written as its replay (`opencorreplay/2`) beside the CellML of
every document it ran (`<replay>.<k>.cellml`, the first the CellML of the
model as loaded). sbml2cellml converts in Rust through its Python bindings,
which the C++ path does not call: it reads the CellML the Python path
converted, so its `instantiate` is the `instantiate` of the Python path and
the conversion is measured on the Python path alone.

`sbmlsim-compare-opencor` replays the calls (`run_cpp`): `instantiate` is the
load of the CellML of the model as loaded into a document and its
instantiation, as `model_opencor.load_document` does it, `simulate` the
replay of every run of the timed simulation on the documents it loaded
before. Both paths materialize the task's requested SBML selections with
the executor's output times, order and units. The replay carries the source
run and sample of each output row, including both sides of timed changes.
The equivalence check compares the resulting arrays bit for bit.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Generator, Sequence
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
REPLAY_SCHEMA: Final = "opencorreplay/2"

#: the version of the result of the harness
RESULT_SCHEMA: Final = "opencorreplay-result/2"

#: the name of the harness
HARNESS: Final = "sbmlsim-compare-opencor"

#: the variable which names the source of the harness, `native/opencor` of
#: the checkout of the package without
SOURCE_VARIABLE: Final = "SBMLSIM_COMPARE_OPENCOR_SOURCE"

#: the suffix of a replay
REPLAY_SUFFIX: Final = ".replay"

#: the message of a C++ measurement of a task without a replay
NO_REPLAY: Final = (
    "the Python path of OpenCOR did not simulate the task, which has no replay"
)

#: the order of the settings of CVODE in a replay, by their names in libOpenCOR
SOLVER_SETTINGS: Final = (
    "relative_tolerance",
    "absolute_tolerance",
    "maximum_number_of_steps",
    "maximum_step",
)


@dataclass
class Call:
    """A run of libOpenCOR of the Python path and what it gave.

    Attributes:
        document: the document it ran, its position in the documents of the
            recording.
        changes: its changes, the name of a variable and its value as the
            text libOpenCOR read.
        start: its initial time.
        end: its last output time.
        steps: its intervals.
        steady: whether the document is a steady state, of a model without a
            variable of integration.
        solver: the settings of CVODE in the order of `SOLVER_SETTINGS`.
    """

    document: int
    changes: list[tuple[str, str]]
    start: float
    end: float
    steps: int
    steady: bool
    solver: tuple[float, float, int, float]


@dataclass
class Recording:
    """The runs of a simulation and the CellML of the documents they ran.

    Attributes:
        documents: the CellML of every document, the first the model as
            loaded.
        names: the variables of the model, the columns of the rows of a run.
        calls: the runs.
        selections: the CellML operands for each requested SBML output.
        rows: the source call, source sample and requested time of each output row.
    """

    documents: list[str]
    names: list[str]
    calls: list[Call]
    selections: list[tuple[str, int, int]] = field(default_factory=list)
    rows: list[tuple[int, int, float]] = field(default_factory=list)
    tolerances: list[dict[str, Any]] = field(default_factory=list)


@contextmanager
def recording(record: Recording, model: Any) -> Generator[None]:
    """Record every run of libOpenCOR of a model while the context lasts.

    `model_opencor.run_document`, which every run of a model calls, is
    replaced by one which records the document, changes, times and solver
    settings and traces each sample into the selected output.

    Args:
        record: the recording, whose documents begin with the CellML of the
            model as loaded.
        model: the loaded model of OpenCOR.
    """
    from sbmlsim_compare.model import model_opencor

    original = model_opencor.run_document
    positions = {id(model.loaded): 0}
    record.documents[:] = [model.loaded.cellml]
    record.names[:] = list(model.loaded.names)

    # During this untimed replay recording only, carry each raw row's origin
    # through the ordinary executor. Row slicing, repeated times around a dose
    # and pre-simulation follow exactly the same control flow as a normal run.
    marker = ":opencor-replay-row:"
    original_reader = model._reader
    instance_reader = "_reader" in vars(model)
    selections = model.selections
    selections_given = model.selections_given
    next_row = 0

    def reader(selection: str) -> Any:
        if selection == marker:
            return lambda values: values[:, len(record.names)]
        return original_reader(selection)

    def recorded(
        document: Any, changes: Sequence[tuple[str, str]], run: Any, settings: Any
    ) -> Any:
        nonlocal next_row
        result = original(document, changes, run, settings)
        if id(document) not in positions:
            positions[id(document)] = len(record.documents)
            record.documents.append(document.cellml)
        if list(document.names) != record.names:
            raise ValueError("the documents of the recording differ in their variables")
        cached = model._tolerance_cache
        report = (
            cached[2]
            if cached is not None
            and cached[0] is document
            and cached[1] == model.absolute_tolerance
            and cached[2]["scalar"] == settings["absolute_tolerance"]
            else {
                "initial_sample": True,
                "scalar": float(settings["absolute_tolerance"]),
            }
        )
        if not record.tolerances or report != record.tolerances[-1]["weights"]:
            record.tolerances.append(
                {"first_call": len(record.calls), "weights": report}
            )
        record.calls.append(
            Call(
                document=positions[id(document)],
                changes=[(str(n), str(v)) for n, v in changes],
                start=float(run.start),
                end=float(run.end),
                steps=int(run.steps),
                steady=bool(document.steady),
                solver=(
                    float(settings["relative_tolerance"]),
                    float(settings["absolute_tolerance"]),
                    int(settings["maximum_number_of_steps"]),
                    float(settings["maximum_step"]),
                ),
            )
        )
        rows = result[0]
        if len(rows) != int(run.steps) + 1:
            raise tasks.TaskError("unexpected number of OpenCOR integration rows")
        origins = np.arange(next_row, next_row + len(rows))
        next_row += len(rows)
        return np.column_stack((rows, origins)), result[1]

    try:
        model._reader = reader
        model.set_selections([*selections, marker])
        model_opencor.run_document = recorded  # ty: ignore[invalid-assignment]
        yield
    finally:
        model_opencor.run_document = original
        if instance_reader:
            model._reader = original_reader
        else:
            vars(model).pop("_reader", None)
        model.selections = selections
        model.selections_given = selections_given


def replay_text(record: Recording, measure: dict[str, Any], stem: str) -> str:
    """Get the replay of the runs of a simulation, every number as a hexadecimal float.

    Args:
        record: the recording.
        measure: how the phases are measured, of the task.
        stem: the name of the replay without its suffix, which the files of
            the CellML of its documents begin with (`<stem>.<k>.cellml`).
    """
    lines = [
        REPLAY_SCHEMA,
        f"measure {measure['repetitions']} {measure['warmups']} {measure['rounds']}",
        f"documents {len(record.documents)}",
        *(f"document {k} {stem}.{k}.cellml" for k in range(len(record.documents))),
        f"calls {len(record.calls)}",
    ]
    for call in record.calls:
        rtol, atol, steps, step = call.solver
        lines += [
            f"run {call.document} {float(call.start).hex()} {float(call.end).hex()} "
            f"{call.steps} {int(call.steady)}",
            f"solver {float(rtol).hex()} {float(atol).hex()} {steps} {float(step).hex()}",
            f"changes {len(call.changes)}",
            *(f"{name} {value}" for name, value in call.changes),
        ]
    lines += [
        f"selections {len(record.selections)}",
        *(f"{op} {a} {b}" for op, a, b in record.selections),
        f"rows {len(record.rows)}",
        *(f"{call} {row} {float(time).hex()}" for call, row, time in record.rows),
    ]
    return "\n".join(lines) + "\n"


def notes_text(
    task_sha: str, names: Sequence[str], version: str, phase: str = tasks.TIMED
) -> str:
    """Get the notes of a replay, after its runs, which the harness does not read."""
    return f"phase {phase}\ntask {task_sha}\nvariables {' '.join(names)}\nlibopencor {version}\n"


@dataclass(frozen=True)
class Notes:
    """What a replay notes after its runs for the C++ path.

    Attributes:
        task: the sha256 of the task.
        phase: timed or agreement.
        names: the variables of the model.
        version: the version of libOpenCOR of the Python path.
    """

    task: str
    phase: str
    names: list[str]
    version: str
    tolerances: list[dict[str, Any]]


def read_notes(text: str) -> Notes:
    """Read the notes of a replay, see `notes_text`.

    Raises:
        ValueError: for a replay without its notes.
    """
    found: dict[str, str] = {}
    tolerances = []
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key == "absolute_tolerances":
            tolerances = json.loads(value)
        if key in ("phase", "task", "variables", "libopencor"):
            found[key] = value
    if set(found) != {"phase", "task", "variables", "libopencor"}:
        raise ValueError(
            "the replay has no notes of its task, its variables and libOpenCOR"
        )
    return Notes(
        task=found["task"],
        phase=found["phase"],
        names=found["variables"].split(),
        version=found["libopencor"],
        tolerances=tolerances,
    )


@dataclass(frozen=True)
class Result:
    """What the harness measured and computed.

    Attributes:
        version: the version of the library of libOpenCOR it linked.
        timings: the time of every round of `instantiate` and `simulate`.
        phases: the selected output of each independently simulated phase.
    """

    version: str
    timings: dict[str, list[float]]
    phases: dict[str, np.ndarray]


def read_result(text: str) -> Result:
    """Read the result of the harness, see `native/opencor/src/main.cpp`.

    Raises:
        ValueError: for a result of another version.
    """
    lines = iter(text.splitlines())
    schema = next(lines, None)
    if schema != RESULT_SCHEMA:
        raise ValueError(
            f"the result of the harness is '{schema}', not {RESULT_SCHEMA}"
        )
    version = ""
    timings: dict[str, list[float]] = {}
    phases: dict[str, np.ndarray] = {}
    for line in lines:
        words = line.split()
        if not words:
            continue
        if words[0] == "version":
            version = words[1]
        elif words[0] in ("instantiate", "simulate"):
            timings[words[0]] = [float.fromhex(w) for w in words[1:]]
        elif words[0] == "phase":
            phase = words[1]
            if phase in phases or phase not in (tasks.TIMED, tasks.AGREEMENT):
                raise ValueError(f"unknown or duplicate OpenCOR result phase {phase}")
            rows, columns = int(words[2]), int(words[3])
            values = [
                [float.fromhex(w) for w in next(lines).split()] for _ in range(rows)
            ]
            phases[phase] = np.asarray(values, dtype=float).reshape(rows, columns)
    if set(phases) != {tasks.TIMED, tasks.AGREEMENT}:
        raise ValueError("the OpenCOR result lacks a simulation phase")
    return Result(version=version, timings=timings, phases=phases)


def libopencor_version() -> str | None:
    """Get the version of the installed libOpenCOR, `None` without it."""
    return m.version_of("libopencor")


def _document(
    task: dict[str, Any],
    model_source: Path | None,
    path: str,
    status: dict[str, Any],
    timings: dict[str, dict[str, Any]],
    output: dict[str, Any] | None,
    version: str | None,
) -> dict[str, Any]:
    """Get a measurement of a path of OpenCOR on a task."""
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation=task["simulation"],
        engine="opencor",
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
        document["outputs"] = output
    if version is not None:
        document["engine"]["options"] = {"libopencor": version}
    if path != "python":
        # a native path runs no python
        document["environment"]["python"] = None
    return document


@dataclass(frozen=True)
class PhaseReplay:
    """The replay of a simulation phase and the CellML of its documents, written beside the Python path.

    Attributes:
        text: the replay with its notes.
        documents: the CellML of every document.
    """

    text: str
    documents: list[str]
    tolerances: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Replay:
    """The two independent solver recordings required to replay a benchmark task."""

    timed: PhaseReplay
    agreement: PhaseReplay


def _record_phase(
    task: dict[str, Any],
    model: tasks.NativeModel,
    loaded: Any,
    simulator: Any,
    version: str | None,
    phase: str,
) -> tuple[dict[str, Any], PhaseReplay]:
    """Record the outputs and independent solver calls at this phase's settings."""
    expected = simulator.simulate(loaded, model.simulation)
    columns = list(expected.columns)
    if columns != task["selections"]:
        raise tasks.TaskError("OpenCOR did not return the task's requested selections")
    record = Recording(documents=[], names=[], calls=[])
    record.selections = [
        ("time", 0, 0),
        *(loaded.selection_indices(c) for c in columns[1:]),
    ]
    with recording(record, loaded):
        traced = simulator.simulate(loaded, model.simulation)
    rows = np.asarray(expected.values)
    trace = np.asarray(traced.values)
    if not np.array_equal(trace[:, :-1].view(np.uint64), rows.view(np.uint64)):
        raise tasks.TaskError("recording changed the OpenCOR simulation")
    offsets = np.cumsum([0, *(c.steps + 1 for c in record.calls)])
    for marker, time in zip(trace[:, -1], rows[:, 0], strict=True):
        origin = int(marker)
        if marker != origin or not 0 <= origin < offsets[-1]:
            raise tasks.TaskError("output row has no corresponding OpenCOR run")
        call = int(np.searchsorted(offsets, origin, side="right") - 1)
        record.rows.append((call, int(origin - offsets[call]), float(time)))
    output = outputs.encode(columns, rows)
    stem = replay_file(task["corpus"]["name"], str(task["model"]["id"]), Path()).stem
    if phase == tasks.AGREEMENT:
        stem += ".agreement"
    return output, PhaseReplay(
        replay_text(record, task["measure"], stem)
        + notes_text(task["sha256"], columns, version or "", phase)
        + "absolute_tolerances "
        + json.dumps(record.tolerances, separators=(",", ":"))
        + "\n",
        record.documents,
        record.tolerances,
    )


def measure_python(
    task: dict[str, Any],
    model: tasks.NativeModel,
    timed: Callable[..., dict[str, Any]],
) -> tuple[dict[str, Any], Replay | None]:
    """Measure the Python path of OpenCOR on a task and record the replay of its timed simulation.

    The simulation is recorded after one which is not, so a document of a
    pre-initialization, which the first simulation converts and keeps, is
    one of the replay as it is in the timed simulations.

    Args:
        task: the task.
        model: its model.
        timed: the timing of a function, the one of the other Python paths.

    Returns:
        The measurement (`opencor`, `python`), whose output `timed` contains
        the requested rows and selections. Its `agreement` output comes from
        a separate run at the agreement settings. The replay is `None`
        for a task the Python path did not simulate; the replay is written
        beside the measurement (`write_replay`).
    """
    source = Path(model.source)
    reason = backends.model_refusal(
        "opencor", m.model_size(source)
    ) or backends.missing("opencor")
    if reason is not None:
        status = m.status(m.UNSUPPORTED, reason, m.UNSUPPORTED)
        return _document(task, source, "python", status, {}, None, None), None
    from sbmlsim_compare.model.model_opencor import convert, load_document

    version = libopencor_version()
    timings: dict[str, dict[str, Any]] = {}
    output = None
    replay = None
    try:
        from sbmlsim_compare.model.model_opencor import OpencorSBMLModel

        loaded = benchmark.load_model(source, benchmark.Engine.OPENCOR)
        if not isinstance(loaded, OpencorSBMLModel):
            raise TypeError(f"The model '{source}' is no model of OpenCOR.")
        loaded.set_selections(list(task["selections"]))
        simulator = benchmark.simulator(
            benchmark.Engine.OPENCOR, **tasks.SETTINGS[tasks.TIMED]
        )
        timed_output, timed_replay = _record_phase(
            task, model, loaded, simulator, version, tasks.TIMED
        )
        sbml = loaded.engine_sbml()
        cellml = loaded.loaded.cellml
        timings["load"] = timed(
            lambda: benchmark.load_model(source, benchmark.Engine.OPENCOR)
        )
        timings["convert"] = timed(lambda: convert(sbml, loaded.label))
        timings["instantiate"] = timed(lambda: load_document(cellml, loaded.label))
        timings["simulate"] = timed(
            lambda: simulator.simulate(loaded, model.simulation),
            task["measure"]["warmups"],
        )
        strict_simulator = benchmark.simulator(
            benchmark.Engine.OPENCOR, **tasks.SETTINGS[tasks.AGREEMENT]
        )
        strict_output, agreement = _record_phase(
            task, model, loaded, strict_simulator, version, tasks.AGREEMENT
        )
        output = {tasks.TIMED: timed_output, tasks.AGREEMENT: strict_output}
        replay = Replay(timed_replay, agreement)
        status = m.status(m.OK, outcome="ok")
    except Exception as err:  # a failure of the model is its measurement
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        status = m.status(code, f"{type(err).__name__}: {err}", code)
        output = None
        replay = None
    document = _document(task, source, "python", status, timings, output, version)
    if replay is not None:
        document["simulation"] = dict(document["simulation"])
        document["simulation"]["absolute_tolerances"] = {
            tasks.TIMED: replay.timed.tolerances,
            tasks.AGREEMENT: replay.agreement.tolerances,
        }
    return document, replay


def replay_file(corpus: str, model_id: str, out: Path) -> Path:
    """Get the file of the replay of a task, beside the measurement of the Python path of OpenCOR."""
    named = {
        "corpus": {"name": corpus},
        "engine": {"name": "opencor"},
        "path": "python",
        "model": {"id": model_id},
    }
    return m.file_of(named, out).with_suffix(REPLAY_SUFFIX)


def document_file(replay: Path, k: int) -> Path:
    """Get the file of the CellML of a document of a replay, `<replay stem>.<k>.cellml` beside it."""
    return replay.with_name(f"{replay.stem}.{k}.cellml")


def write_replay(replay: Replay | None, file: Path) -> None:
    """Write a replay and the CellML of its documents, or remove the ones of an earlier run."""
    strict_file = file.with_suffix(".agreement.replay")
    for path, part in (
        (file, replay.timed if replay else None),
        (strict_file, replay.agreement if replay else None),
    ):
        for old in path.parent.glob(f"{path.stem}.*.cellml"):
            old.unlink()
        if part is None:
            path.unlink(missing_ok=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        for k, cellml in enumerate(part.documents):
            document_file(path, k).write_text(cellml, encoding="utf-8")
        path.write_text(part.text, encoding="utf-8")


def harness_source() -> Path:
    """Get the source of the harness: `SBMLSIM_COMPARE_OPENCOR_SOURCE`, else `native/opencor` of the checkout."""
    named = os.environ.get(SOURCE_VARIABLE)
    if named:
        return Path(named)
    return Path(__file__).resolve().parents[3] / "native" / "opencor"


def library_name(version: str) -> str:
    """Get the name of the C++ library of a release of libOpenCOR for linux on Intel."""
    return f"libOpenCOR-{version}-Linux-Intel-Shared"


def build_harness(library: Path, build_root: Path, source: Path | None = None) -> Path:
    """Build the harness against the C++ library of a release of libOpenCOR, kept per source and library.

    Args:
        library: the directory of the unpacked library, with `include` and
            `lib`, see `native/opencor/fetch_libopencor.sh`.
        build_root: the directory of the builds.
        source: the source of the harness, see `harness_source`.

    Returns:
        The harness.

    Raises:
        subprocess.CalledProcessError: if CMake fails.
    """
    source = source or harness_source()
    build = build_root / f"{library.name}-{_build_key(source, library)}"
    executable = build / HARNESS
    if executable.is_file():
        return executable
    cmake = shutil.which("cmake") or "cmake"
    subprocess.run(
        [
            cmake,
            "-S",
            str(source),
            "-B",
            str(build),
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DLIBOPENCOR_DIR={library}",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        [cmake, "--build", str(build), "--parallel"],
        check=True,
        capture_output=True,
        text=True,
    )
    return executable


def _build_key(source: Path, library: Path) -> str:
    """Get the key of a build of the harness: the sha256 of its source and of the library, 12 digits."""
    digest = hashlib.sha256()
    for file in sorted(
        p for p in source.rglob("*") if p.is_file() and "build" not in p.parts
    ):
        digest.update(file.relative_to(source).as_posix().encode())
        digest.update(file.read_bytes())
    for file in sorted((library / "lib").glob("libOpenCOR*")):
        digest.update(file.name.encode())
        digest.update(m.file_sha256(file).encode())
    return digest.hexdigest()[:12]


def fetch_library(directory: Path, version: str | None = None) -> Path:
    """Get the C++ library of the release of libOpenCOR the Python path runs, downloaded once.

    Args:
        directory: the directory of the libraries.
        version: the version, the installed one of `libopencor` without.

    Returns:
        The directory of the unpacked library.

    Raises:
        RuntimeError: without libOpenCOR installed and without a version.
        subprocess.CalledProcessError: if the download fails.
    """
    version = version or libopencor_version()
    if version is None:
        raise RuntimeError(
            "libOpenCOR is not installed, the version of its library is unknown"
        )
    script = harness_source() / "fetch_libopencor.sh"
    found = subprocess.run(
        ["bash", str(script), version, str(directory)],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(found.stdout.strip().splitlines()[-1])


def prepare_harness(libraries: Path, build_root: Path) -> Path:
    """Get the harness built against the library of the installed libOpenCOR, see `fetch_library`."""
    return build_harness(fetch_library(libraries), build_root)


def measure_cpp(
    task_path: Path, out: Path, harness: Path | Callable[[], Path]
) -> dict[str, Any]:
    """Measure the C++ path of OpenCOR on a task: run the replay of its Python path.

    A task without a replay, whose Python path of OpenCOR did not simulate
    it, is a measurement of the status `unsupported`, which the check
    reports as not compared.

    Args:
        task_path: the file of the task.
        out: the directory of the measurements, which holds the replay.
        harness: the harness or a function which prepares it when a replay needs it.

    Returns:
        The measurement (`opencor`, `cpp`).

    Raises:
        TaskError: for a replay of another task.
    """
    task = tasks.read_task(task_path)
    source = task_path.parent / task["sbml"]["file"]
    if reason := backends.model_refusal("opencor", m.model_size(source)):
        status = m.status(m.UNSUPPORTED, reason, m.UNSUPPORTED)
        return _document(task, source, "cpp", status, {}, None, None)
    replay = replay_file(task["corpus"]["name"], str(task["model"]["id"]), out)
    strict_file = replay.with_suffix(".agreement.replay")
    if not replay.is_file():
        if strict_file.is_file():
            raise tasks.TaskError("the OpenCOR timed replay is missing")
        status = m.status(m.UNSUPPORTED, NO_REPLAY, m.UNSUPPORTED)
        return _document(task, None, "cpp", status, {}, None, None)
    noted = read_notes(replay.read_text(encoding="utf-8"))
    if noted.task != task["sha256"]:
        raise tasks.TaskError(
            f"{replay}: the replay is of the task {noted.task}, not {task['sha256']}"
        )
    if not strict_file.is_file():
        raise tasks.TaskError(
            "the OpenCOR agreement replay is missing; rerun the Python native path"
        )
    strict = read_notes(strict_file.read_text(encoding="utf-8"))
    if (
        noted.phase != tasks.TIMED
        or strict.phase != tasks.AGREEMENT
        or strict.task != task["sha256"]
        or strict.names != noted.names
        or strict.version != noted.version
    ):
        raise tasks.TaskError(
            "the OpenCOR phase replays do not match the task and each other"
        )
    executable = harness() if callable(harness) else harness
    try:
        with tempfile.TemporaryDirectory(dir=replay.parent) as directory:
            result_file = Path(directory) / "output.result"
            subprocess.run(
                [str(executable), str(replay), str(strict_file), str(result_file)],
                check=True,
                capture_output=True,
                text=True,
            )
            result = read_result(result_file.read_text(encoding="utf-8"))
    except subprocess.CalledProcessError as err:
        message = str(err.stderr or err.stdout or err).strip()
        status = m.status(
            m.FAILED, f"the C++ path of OpenCOR failed: {message}", m.FAILED
        )
        return _document(task, None, "cpp", status, {}, None, None)
    measure = task["measure"]
    timings = {
        "instantiate": m.timing(
            result.timings["instantiate"], calls=measure["repetitions"], warmups=0
        ),
        "simulate": m.timing(
            result.timings["simulate"],
            calls=measure["repetitions"],
            warmups=measure["warmups"],
        ),
    }
    if noted.names != task["selections"] or result.version != noted.version:
        raise tasks.TaskError(
            "OpenCOR replay did not return the task's requested output"
        )
    if any(values.shape[1] != len(noted.names) for values in result.phases.values()):
        raise tasks.TaskError("OpenCOR replay returned an unexpected number of columns")
    output = {
        phase: outputs.encode(noted.names, values)
        for phase, values in result.phases.items()
    }
    document = _document(
        task, None, "cpp", m.status(m.OK, outcome="ok"), timings, output, result.version
    )
    if noted.tolerances or strict.tolerances:
        document["simulation"] = dict(document["simulation"])
        document["simulation"]["absolute_tolerances"] = {
            tasks.TIMED: noted.tolerances,
            tasks.AGREEMENT: strict.tolerances,
        }
    return document


def run_cpp(
    directory: Path,
    out: Path,
    harness: Path | Callable[[], Path],
    ids: Sequence[str] | None = None,
) -> list[Path]:
    """Measure every task of a directory on the C++ path of OpenCOR into measurements.

    Args:
        directory: the directory of the tasks.
        out: the directory of the measurements.
        harness: the harness or a function which prepares it when a replay needs it.
        ids: the models, every task without.

    Returns:
        The measurements written.
    """
    written = []
    for path in tasks.task_files(directory):
        task = tasks.read_task(path)
        if ids and task["model"]["id"] not in ids:
            continue
        written.append(m.write(measure_cpp(path, out, harness), out))
    return written
