"""The C++ path of COPASI: the replay of its simulations and their measurement.

The Python path of COPASI runs a plan through an executor which walks the
segments of the simulation, shifts the comparisons of the triggers at their
threshold and fires the events of the model between the runs of LSODA
(`sbmlsim_compare.simulator.executor_copasi`). What the C++ path measures is
the simulation that executor runs, not a re-implementation of it: a replay is
written for a plan the harness executes with the same calls into COPASI, and
refused with its reason for every other one (`Unsupported`), as the C++ path
of roadrunner refuses a plan of its own (`sbmlsim_compare.native.segments`).

A replay (`copasireplay/1`, every number a hexadecimal float, so a value
crosses the two paths bitwise) carries what the harness needs and nothing of
the model:

- `sbml`, the file beside the replay with the text COPASI imported, which the
  Python path writes from its model (`CopasiSBMLModel.imported_sbml`): the
  SBML of the task with the comparisons shifted, the triggers of the start
  and the targets of the events added and the annotations and distrib
  removed, so both paths import one text;
- `method`, the parameters of LSODA the Python path set, by their names in
  COPASI (`model_copasi.LSODA_PARAMETERS`), one block per simulation: the
  timed one, which the harness measures, and the one of the agreement with
  the engine core at the tight tolerances of `tasks.SETTINGS`, which it runs
  once. The two differ in their tolerances and in nothing else, so the plan,
  the output times, the initial values and the selections are shared;
- `loaded`, the complete initial state of the math container as the model was
  loaded, which an initialization sets back (`CopasiSBMLModel._restore`);
- `initial`, the initial values the pre-initialization of the plan sets, by
  the common name of their entity, which the harness sets and then evaluates
  the initial values which depend on them (`CModel::updateInitialValues`), as
  `CopasiSBMLModel.initialize` does;
- `select`, the common name of every column of the output with the factor the
  output of COPASI is multiplied by (`CopasiSBMLModel.output_transform`: the
  particle number of an amount into an amount);
- `run`, the start, the end and the duration of COPASI
  (`executor_copasi._duration`), and `times`, the output times of the run.

The harness (`native/copasi/src/main.cpp`) imports the text, runs every
simulation once for its rows, and measures `load` (the import) and `simulate`
(the initialization and the run of the timed simulation) over the rounds of
the task. The equivalence check compares the rows of the timed simulation
with the ones of the Python path and the rows of the agreement with the ones
of the engine core (`sbmlsim_compare.native.check`); a path which replays the
timed simulation alone has no agreement, and the dashboard draws no row for
it.
"""

from __future__ import annotations

import logging
import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends, benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare.native import outputs, tasks
from sbmlsim_compare.native.segments import Unsupported

logger = logging.getLogger(__name__)

#: the version of a replay
REPLAY_SCHEMA: Final = "copasireplay/2"

#: the version of the result of the harness
RESULT_SCHEMA: Final = "copasireplay-result/2"

#: the name of the harness
HARNESS: Final = "sbmlsim-compare-copasi"

#: the variable which names the source of the harness, `native/copasi` of the
#: checkout of the package without
SOURCE_VARIABLE: Final = "SBMLSIM_COMPARE_COPASI_SOURCE"

#: the variable which names the workspace of the build of COPASI,
#: `native/copasi/build_copasi.sh` wrote
WORKSPACE_VARIABLE: Final = "SBMLSIM_COMPARE_COPASI_WORKSPACE"

#: the suffix of the replay of a task beside its measurement
REPLAY_SUFFIX: Final = ".replay"

#: the suffix of the SBML beside a replay, the text COPASI imports
SBML_SUFFIX: Final = ".xml"

#: the status of a measurement without a replay, a plan the harness does not
#: execute
NO_REPLAY: Final = (
    "the Python path wrote no replay of this task, which the C++ harness executes"
)


@dataclass(frozen=True)
class Replay:
    """What the harness needs to run the simulation the Python path ran.

    Attributes:
        sbml: the text COPASI imported.
        method: the parameters of LSODA of the timed simulation, by their name
            in COPASI, each with its kind (`double` or `uint`) and its value.
        agreement_method: the same of the simulation of the agreement with
            the engine core, the tight tolerances of `tasks.SETTINGS`.
        loaded: the complete initial state of the math container as loaded.
        initial: the initial values the pre-initialization sets: the common
            name of the entity, the kind (`value` or `concentration`) and the
            value, in the order the Python path sets them.
        selections: the common name of every column of the output with the
            factor it is multiplied by.
        start: the start of the run.
        end: its end.
        duration: the duration COPASI is given, whose sum with the start is
            the end (`executor_copasi._duration`).
        times: the output times of the run.
    """

    sbml: str
    method: list[tuple[str, str, float]]
    agreement_method: list[tuple[str, str, float]]
    loaded: list[float]
    initial: list[tuple[str, str, float]]
    selections: list[tuple[str, float]]
    start: float
    end: float
    duration: float
    times: list[float]
    columns: list[str] = field(default_factory=list)


def _method(model: Any) -> list[tuple[str, str, float]]:
    """Get the parameters of LSODA a model of COPASI is set up with."""
    from sbmlsim_compare.model import model_copasi

    method = model.dm.getTask("Time-Course").getMethod()
    found: list[tuple[str, str, float]] = []
    for setting, name in model_copasi.LSODA_PARAMETERS.items():
        parameter = method.getParameter(name)
        kind = "uint" if setting == "maximum_num_steps" else "double"
        value = (
            float(parameter.getUIntValue())
            if kind == "uint"
            else float(parameter.getDblValue())
        )
        found.append((name, kind, value))
    return found


def record(
    model: Any,
    plan: Any,
    selections: Sequence[str],
    agreement_method: list[tuple[str, str, float]] | None = None,
) -> Replay:
    """Get the replay of a plan on a model of COPASI.

    Args:
        model: the model of COPASI (`CopasiSBMLModel`) the plan was compiled
            against, loaded and initialized.
        plan: the plan of the simulation.
        selections: the columns of the output.
        agreement_method: the parameters of LSODA of the simulation of the
            agreement with the engine core, the ones of the model without.

    Returns:
        The replay.

    Raises:
        Unsupported: for a plan the harness does not execute, with the reason.
    """
    # the engine of the executor is imported only where a model of COPASI is
    from sbmlsim.simulator.plan import OutputMode

    from sbmlsim_compare.simulator import executor_copasi

    symbols = model.symbols
    if symbols.events:
        raise Unsupported(
            f"the model has {len(symbols.events)} events, which the executor of "
            "COPASI fires itself and the C++ harness does not"
        )
    if plan.output is not OutputMode.TIMES:
        raise Unsupported("the output is the steps of the integrator, not times")
    if plan.steady_state is not None or plan.steady_state_output is not None:
        raise Unsupported("the simulation has a steady state")
    if plan.events:
        raise Unsupported(
            f"the simulation has {len(plan.events)} changes, which split it into "
            "segments the C++ harness does not walk"
        )
    if float(plan.start) != 0.0:
        raise Unsupported("the simulation does not start at the time 0")
    for assignment in plan.preinit:
        if assignment.value is None:
            raise Unsupported(
                f"the value of '{assignment.target}' before the initialization is "
                f"the formula '{assignment.formula}', the C++ harness sets numbers"
            )

    parameters = _method(model)
    agreement = parameters if agreement_method is None else list(agreement_method)

    mc = model.mc
    loaded = model._loaded_state
    initial: list[tuple[str, str, float]] = []
    quantity = mc.getQuantity2NumberFactor()
    for assignment in plan.preinit:
        entity = model.entities[symbols.entity(assignment.target)]
        cn = str(entity.getCN().getString())
        value = float(assignment.value)
        if _is_concentration(assignment.kind):
            initial.append((cn, "concentration", value))
        elif _is_amount(assignment.kind):
            initial.append((cn, "value", value * quantity))
        else:
            initial.append((cn, "value", value))

    columns = list(selections)
    cns = model.output_cns(columns)
    scale = model.output_transform(columns)(np.ones(len(columns)))
    end = float(plan.end)
    return Replay(
        sbml=model.imported_sbml,
        method=parameters,
        agreement_method=agreement,
        loaded=[float(loaded.get(i)) for i in range(loaded.size())],
        initial=initial,
        selections=list(zip(cns, (float(s) for s in scale), strict=True)),
        start=0.0,
        end=end,
        duration=float(executor_copasi._duration(0.0, end, False)),
        times=[float(t) for t in plan.times],
        columns=columns,
    )


def _is_concentration(kind: Any) -> bool:
    """Whether a target of a plan is the concentration of a species."""
    from sbmlsim.model.symbols import TargetKind

    return kind is TargetKind.SPECIES_CONCENTRATION


def _is_amount(kind: Any) -> bool:
    """Whether a target of a plan is the amount of a species."""
    from sbmlsim.model.symbols import TargetKind

    return kind is TargetKind.SPECIES_AMOUNT


def replay_text(replay: Replay, measure: dict[str, Any]) -> str:
    """Get the replay as the harness reads it, every number a hexadecimal float."""
    lines = [
        REPLAY_SCHEMA,
        f"measure {measure['repetitions']} {measure['warmups']} {measure['rounds']}",
    ]
    for phase, parameters in (
        (tasks.TIMED, replay.method),
        (tasks.AGREEMENT, replay.agreement_method),
    ):
        lines.append(f"method {phase} {len(parameters)}")
        for name, kind, value in parameters:
            number = str(int(value)) if kind == "uint" else float(value).hex()
            lines.append(f"parameter {kind} {number} {name}")
    lines.append(
        " ".join(
            ["loaded", str(len(replay.loaded))]
            + [float(v).hex() for v in replay.loaded]
        )
    )
    lines.append(f"initial {len(replay.initial)}")
    for cn, kind, value in replay.initial:
        lines.append(f"set {kind} {float(value).hex()} {cn}")
    lines.append(f"select {len(replay.selections)}")
    for cn, factor in replay.selections:
        lines.append(f"column {float(factor).hex()} {cn}")
    lines.append(
        f"run {float(replay.start).hex()} {float(replay.end).hex()} "
        f"{float(replay.duration).hex()}"
    )
    lines.append(
        " ".join(
            ["times", str(len(replay.times))] + [float(t).hex() for t in replay.times]
        )
    )
    return "\n".join(lines) + "\n"


def notes_text(sbml: Path, task_sha256: str, columns: Sequence[str]) -> str:
    """Get the notes of a replay, which the harness ignores and the check reads."""
    return f"sbml {sbml.name}\ntask {task_sha256}\ncolumns {' '.join(columns)}\n"


@dataclass(frozen=True)
class Notes:
    """The notes of a replay: the SBML beside it, the task and the columns."""

    sbml: str
    task: str
    columns: list[str]


def read_notes(text: str) -> Notes:
    """Read the notes of a replay.

    Raises:
        ValueError: if the replay carries no notes.
    """
    found: dict[str, str] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(" ")
        if key in ("sbml", "task", "columns"):
            found[key] = rest
    if not {"sbml", "task", "columns"} <= found.keys():
        raise ValueError("the replay carries no notes of its task")
    return Notes(
        sbml=found["sbml"], task=found["task"], columns=found["columns"].split()
    )


@dataclass(frozen=True)
class Result:
    """What the harness measured and computed.

    Attributes:
        timings: the time of every round of `load` and `simulate`.
        phases: the rows of every simulation by its name (`timed` and
            `agreement`), a column per selection.
        version: the version COPASI reports of itself, which must be the one
            of the wheel of the Python path: the CMake of COPASI falls back
            to 4.12.65 where its source carries no generated
            `CopasiVersion.h`, which would publish the wrong version beside
            the wheel's.
    """

    timings: dict[str, list[float]]
    phases: dict[str, np.ndarray]
    version: str = ""


def read_result(text: str) -> Result:
    """Read the result of the harness, see `native/copasi/src/main.cpp`.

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
    phases: dict[str, np.ndarray] = {}
    version = ""
    for line in lines:
        words = line.split()
        if not words:
            continue
        if words[0] == "version":
            version = words[1]
        elif words[0] in ("load", "simulate"):
            timings[words[0]] = [float.fromhex(w) for w in words[1:]]
        elif words[0] == "rows":
            phase, count, width = words[1], int(words[2]), int(words[3])
            values = [
                [float.fromhex(w) for w in next(lines).split()] for _ in range(count)
            ]
            phases[phase] = np.array(values, dtype=float).reshape(count, width)
    return Result(timings=timings, phases=phases, version=version)


def replay_file(corpus: str, model_id: str, out: Path) -> Path:
    """Get the file of the replay of a model beside the measurement of the Python path."""
    document = {
        "corpus": {"name": corpus},
        "engine": {"name": "copasi"},
        "path": "python",
        "model": {"id": model_id},
    }
    return m.file_of(document, out).with_suffix(REPLAY_SUFFIX)


def write_replay(replay: Replay, task: dict[str, Any], out: Path) -> Path:
    """Write the replay of a task and the SBML COPASI imports beside it.

    Args:
        replay: the replay.
        task: the task it is of.
        out: the directory of the measurements.

    Returns:
        The file of the replay.
    """
    path = replay_file(task["corpus"]["name"], task["model"]["id"], out)
    path.parent.mkdir(parents=True, exist_ok=True)
    sbml = path.with_suffix(SBML_SUFFIX)
    sbml.write_text(replay.sbml, encoding="utf-8")
    path.write_text(
        replay_text(replay, task["measure"])
        + notes_text(sbml, task["sha256"], replay.columns),
        encoding="utf-8",
    )
    return path


def harness_source() -> Path:
    """Get the source of the harness, `native/copasi` of the checkout without the variable."""
    given = os.environ.get(SOURCE_VARIABLE)
    if given:
        return Path(given)
    return Path(__file__).resolve().parents[3] / "native" / "copasi"


def workspace() -> Path:
    """Get the workspace of the build of COPASI, see `native/copasi/build_copasi.sh`.

    Returns:
        The workspace, of the variable or the default of the build script.

    Raises:
        FileNotFoundError: if it holds no build of COPASI.
    """
    from sbmlsim_compare.native import copasi_build

    given = os.environ.get(WORKSPACE_VARIABLE)
    root = (
        Path(given)
        if given
        else Path.home()
        / ".cache"
        / "sbmlsim-compare"
        / "copasi"
        / copasi_build.installed_version()
    )
    if not (root / "build" / "copasi" / "libCOPASISE.a").is_file():
        raise FileNotFoundError(
            f"'{root}' holds no build of COPASI: run "
            f"`native/copasi/build_copasi.sh -w {root}` first."
        )
    return root


def _build_key(source: Path, root: Path) -> str:
    """Get the key of a build of the harness: its source and the build of COPASI."""
    import hashlib

    digest = hashlib.sha256()
    for file in sorted(source.rglob("*")):
        if file.is_file() and file.suffix in (".cpp", ".h", ".txt"):
            digest.update(file.name.encode("utf-8"))
            digest.update(file.read_bytes())
    for record in ("VERSION", "FLAGS"):
        path = root / "install" / record
        digest.update(path.read_bytes() if path.is_file() else b"")
    return digest.hexdigest()[:12]


def build_harness(
    build_root: Path, root: Path | None = None, source: Path | None = None
) -> Path:
    """Build the harness of the C++ path against a build of COPASI.

    Args:
        build_root: where the build tree goes.
        root: the workspace of the build of COPASI, the default without.
        source: the source of the harness, `native/copasi` without.

    Returns:
        The executable.

    Raises:
        FileNotFoundError: if the workspace holds no build of COPASI.
        subprocess.CalledProcessError: if cmake fails.
    """
    source = harness_source() if source is None else source
    root = workspace() if root is None else root
    build = Path(build_root) / f"copasi-{_build_key(source, root)}"
    harness = build / HARNESS
    if harness.is_file():
        return harness
    build.mkdir(parents=True, exist_ok=True)
    flags = (root / "install" / "FLAGS").read_text(encoding="utf-8").split()
    compile_flags = " ".join(f for f in flags if f.startswith("-"))
    subprocess.run(
        [
            "cmake",
            "-S",
            str(source),
            "-B",
            str(build),
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCOPASI_WORKSPACE={root}",
            f"-DCMAKE_CXX_FLAGS={compile_flags}",
            f"-DCMAKE_C_FLAGS={compile_flags}",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["cmake", "--build", str(build), "--parallel"],
        check=True,
        capture_output=True,
        text=True,
    )
    return harness


def _document(
    task: dict[str, Any],
    path: str,
    status: dict[str, Any],
    timings: dict[str, Any],
    output: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    """Build the measurement of a path of COPASI on a task.

    Args:
        task: the task.
        path: `python` or `cpp`.
        status: the status of the measurement.
        timings: its timings.
        output: the encoded output of every simulation by its name (`timed`
            and `agreement`), `None` for a measurement without one.

    Returns:
        The measurement.
    """
    config = task["measure"]
    sbml = tasks.source_file(task["model"]["source"])
    document = m.measurement(
        corpus=task["corpus"]["name"],
        corpus_version=task["corpus"]["version"],
        model_id=task["model"]["id"],
        source=task["model"]["source"],
        sha256=task["model"]["sha256"],
        simulation=task["simulation"],
        engine="copasi",
        path=path,
        status=status,
        timings=timings,
        values={key: float(value) for key, value in config.items()},
        tags=task["model"]["tags"],
        size=m.model_size(sbml) if sbml.is_file() else None,
    )
    document["task"] = {"file": task["file"], "sha256": task["sha256"]}
    if output is not None:
        document["outputs"] = dict(output)
    if path != "python":
        document["environment"]["python"] = None
    return document


def measure_cpp(
    task_path: Path, out: Path, build_root: Path, root: Path | None = None
) -> dict[str, Any]:
    """Measure the C++ path of COPASI on a task and write the measurement.

    Args:
        task_path: the file of the task.
        out: the directory of the measurements, which holds the replay the
            Python path wrote.
        build_root: where the harness is built.
        root: the workspace of the build of COPASI, the default without.

    Returns:
        The measurement.

    Raises:
        tasks.TaskError: if the replay is of another task.
    """
    task = tasks.read_task(task_path)
    replay = replay_file(task["corpus"]["name"], task["model"]["id"], out)
    if not replay.is_file():
        return _document(
            task, "cpp", m.status(m.UNSUPPORTED, NO_REPLAY, m.UNSUPPORTED), {}, None
        )
    notes = read_notes(replay.read_text(encoding="utf-8"))
    if notes.task != task["sha256"]:
        raise tasks.TaskError(
            f"the replay is of the task {notes.task}, not of {task['sha256']}"
        )
    result_file = replay.with_suffix(".result")
    try:
        harness = build_harness(build_root, root)
        subprocess.run(
            [str(harness), str(replay), str(result_file)],
            check=True,
            capture_output=True,
            text=True,
        )
        result = read_result(result_file.read_text(encoding="utf-8"))
    except (subprocess.CalledProcessError, FileNotFoundError) as error:
        message = getattr(error, "stderr", None) or str(error)
        return _document(
            task, "cpp", m.status(m.FAILED, str(message)[-500:], m.FAILED), {}, None
        )
    finally:
        result_file.unlink(missing_ok=True)
    version = m.exact_version("python-copasi")
    if result.version != version:
        return _document(
            task,
            "cpp",
            m.status(
                m.FAILED,
                f"the harness links COPASI {result.version}, the Python path runs "
                f"python-copasi {version}: a build whose source carries no generated "
                f"CopasiVersion.h reports the fallback 4.12.65 of its CMake",
                m.FAILED,
            ),
            {},
            None,
        )
    config = task["measure"]
    timings = {
        "load": m.timing(result.timings.get("load", []), calls=1, warmups=0),
        "simulate": m.timing(
            result.timings.get("simulate", []),
            calls=config["repetitions"],
            warmups=config["warmups"],
        ),
    }
    units = outputs.units_of(tasks.source_file(task["model"]["source"]), notes.columns)
    output = {
        phase: outputs.encode(notes.columns, rows, units)
        for phase, rows in result.phases.items()
    }
    if tasks.TIMED not in output:
        return _document(
            task,
            "cpp",
            m.status(m.FAILED, "the harness wrote no timed simulation", m.FAILED),
            {},
            None,
        )
    document = _document(task, "cpp", m.status(m.OK, outcome="ok"), timings, output)
    document["engine"]["version"] = version
    return document


def run_cpp(
    directory: Path,
    out: Path,
    build_root: Path,
    ids: Sequence[str] | None = None,
    build_only: bool = False,
    root: Path | None = None,
) -> list[Path]:
    """Measure the C++ path of COPASI on the tasks of a directory.

    Args:
        directory: the directory of the tasks.
        out: the directory of the measurements.
        build_root: where the harness is built.
        ids: the models to measure, all without.
        build_only: build the harness and measure nothing.
        root: the workspace of the build of COPASI, the default without.

    Returns:
        The files of the measurements.
    """
    if build_only:
        build_harness(build_root, root)
        return []
    written: list[Path] = []
    for task_path in tasks.task_files(directory):
        task = tasks.read_task(task_path)
        if ids is not None and task["model"]["id"] not in ids:
            continue
        written.append(m.write(measure_cpp(task_path, out, build_root, root), out))
    return written


def measure_python(
    task: dict[str, Any],
    model: tasks.NativeModel,
    timed: Callable[..., dict[str, Any]],
) -> tuple[dict[str, Any], Replay | None]:
    """Measure the Python path of COPASI on a task and record its replay.

    The phases: `load`, the model in COPASI, and `simulate`,
    `Simulator.simulate` of sbmlsim-compare of the timed simulation, the whole
    Python path of the engine. The output is the one of an untimed simulation
    of the selections of the task, so that the check reads the same columns as
    of the other engines. Without python-copasi installed the measurement is
    `unsupported`, as the one of AMICI is.

    Args:
        task: the task.
        model: the model of the task.
        timed: how a call is timed over the rounds of the task.

    Returns:
        The measurement and the replay of the simulation, `None` for a plan
        the C++ harness does not execute (the reason is logged).
    """
    config = task["measure"]
    timings: dict[str, dict[str, Any]] = {}
    source = Path(model.source)
    output: dict[str, Any] | None = None
    replay: Replay | None = None
    reason = backends.missing("copasi")
    if reason is not None:
        status = m.status(m.UNSUPPORTED, reason, m.UNSUPPORTED)
    else:
        status = m.status(m.OK, outcome="ok")
        try:
            loaded = benchmark.load_model(source, benchmark.Engine.COPASI)
            loaded.set_selections(list(task["selections"]))
            simulator = benchmark.simulator(
                benchmark.Engine.COPASI, **tasks.SETTINGS[tasks.TIMED]
            )
            simulated = simulator.simulate(loaded, model.simulation)
            columns = list(simulated.columns)
            units = outputs.units_of(source, columns)
            output = {tasks.TIMED: outputs.encode(columns, simulated.values, units)}
            timings["load"] = timed(
                lambda: benchmark.load_model(source, benchmark.Engine.COPASI)
            )
            timings["simulate"] = timed(
                lambda: simulator.simulate(loaded, model.simulation), config["warmups"]
            )
            # the simulation of the agreement with the engine core, at the
            # tight tolerances: the equivalence check compares it with the
            # core and the dashboard draws no row for a path which has none
            strict = benchmark.simulator(
                benchmark.Engine.COPASI, **tasks.SETTINGS[tasks.AGREEMENT]
            )
            agreed = strict.simulate(loaded, model.simulation)
            output[tasks.AGREEMENT] = outputs.encode(
                list(agreed.columns), agreed.values, units
            )
            # the parameters of LSODA the strict simulator set, which the
            # harness runs its own agreement with; the timed simulation is
            # run again so the model carries its settings when it is recorded
            agreement_method = _method(loaded)
            simulator.simulate(loaded, model.simulation)
            replay = _recorded(loaded, model.simulation, columns, agreement_method)
        except Exception as err:  # a failure of the model is its measurement
            code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
            status = m.status(code, f"{type(err).__name__}: {err}", code)
            output = None
            replay = None
    return _document(task, "python", status, timings, output), replay


def _recorded(
    model: Any,
    simulation: Any,
    columns: Sequence[str],
    agreement_method: list[tuple[str, str, float]] | None = None,
) -> Replay | None:
    """Record the replay of a simulation, `None` for a plan the harness does not execute."""
    from sbmlsim.simulator.plans import simulation_plan

    try:
        return record(
            model, simulation_plan(model, simulation), columns, agreement_method
        )
    except Unsupported as reason:
        logger.info("no replay of COPASI for '%s': %s", model.label, reason)
        return None
