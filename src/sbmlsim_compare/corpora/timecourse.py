"""The time courses of a model on every engine, compared with the engine core.

The corpora without reference values (BioModels and the complex models) share
this runner: a model (`TimecourseModel`) is an SBML file with one or more
simulations (`TimecourseRun`), each a time course at given output times with
values set before the initialization and changes at times (the doses of a
dosing scheme). Every engine loads the model once and simulates its runs in turn; the
engine core runs first, at the tolerances `TOLERANCES` like every engine and
a second time at the tighter `REFERENCE_TOLERANCES`. That second result is
the reference: every engine, the core at the tolerances of the simulation
among them, is compared with it by the mixed criterion of the benchmark
(`measurement.scaled_agreement`).

The difference of the core at the tolerances of the simulation from the
reference is the integration error of the core, and it is measured because
it is not small on every model: a solution which amplifies the error of an
integration (an oscillator whose phase drifts, a switch near its threshold)
is further from the reference than the bound of the criterion on a correct
engine. On such a run the bound decides nothing, and an engine whose
difference is explained by the integration error is `sensitive` and not
`differs`: every column which is beyond its bound differs from the reference
by at most `SENSITIVE_FACTOR` times the error of the core in that column
(`measurement.error_multiple`). An engine which is further away differs, and
so does an engine beyond the bound in a column the core integrates to less
than a `SENSITIVE_FACTOR`th of it.

The outcome of a run, the word of its baseline:

| outcome | engine | meaning |
| --- | --- | --- |
| `pass` | any | it simulates the run within the criterion of the reference |
| `sensitive` | any | beyond the criterion, within the measured integration error of the core |
| `differs` | another | beyond the criterion and the integration error of the core |
| `no_reference` | another | it simulates the run, the core does not |
| `not_read` | any | the engine does not load the model |
| `simulation_error` | any | the engine does not simulate the run |
| `not_compared` | any | the run selects nothing of the model but the time |

A comparison of the time alone does not pass either: nothing of the model is
compared. A run the core does not integrate at the tolerances of the
reference (it stops at the limit of its steps, or the step falls below the
resolution of the time) has no measured error: the core at the tolerances of
the simulation is its reference, the core passes with the reason as its
message and the other engines pass or differ by the criterion alone.

With `timecourses` a measurement of a simulated run carries its time course
as the output `timecourse` (`TIMECOURSE`), which the published results of a
run show per model: the time and the columns the figure of the model shows,
the ones where the engines differ most first and `TIMECOURSE_COLUMNS` at most
(`shown_columns`), thinned to the rows which are visibly apart
(`thinned_rows`).
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.engine import UnsupportedModelError

#: the settings of the integrator of every engine, the ones of the benchmark at
#: which the engines agree (`benchmark.TIGHT`)
TOLERANCES: Final[dict[str, float]] = {
    "absolute_tolerance": 1e-12,
    "relative_tolerance": 1e-10,
}

#: the settings of the integrator of the reference, the engine core a
#: thousand times tighter than the simulation in both tolerances
REFERENCE_TOLERANCES: Final[dict[str, float]] = {
    "absolute_tolerance": 1e-15,
    "relative_tolerance": 1e-13,
}

#: the steps the integration of the reference may take between two output
#: times, a hundred times the limit of a simulation: an integration at tighter
#: tolerances takes more steps
REFERENCE_STEPS: Final = 2_000_000

#: the largest difference of a column beyond its bound, in units of the
#: integration error of the core in that column, which the error explains
#: (`measurement.error_multiple`)
SENSITIVE_FACTOR: Final = 10.0

PASS: Final = "pass"
SENSITIVE: Final = "sensitive"
DIFFERS: Final = "differs"
NO_REFERENCE: Final = "no_reference"
NOT_READ: Final = "not_read"
SIMULATION_ERROR: Final = "simulation_error"
NOT_COMPARED: Final = "not_compared"

#: the name of the output of a measurement which carries its time course
TIMECOURSE: Final = "timecourse"


def _span_units(values: np.ndarray) -> np.ndarray:
    """Get values in units of the span of their finite values, 0 for a column of no span."""
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return np.zeros_like(values)
    low, high = float(finite.min()), float(finite.max())
    if not high > low:
        return np.where(np.isfinite(values), 0.0, values)
    return (values - low) / (high - low)


def thinned_rows(columns: Mapping[str, np.ndarray]) -> np.ndarray:
    """Get the rows of a time course which are visibly apart on a plot of each column.

    The thinning of the lines of a chart of sbmlsim-core
    (`sbmlsim_core.chart.thinning.kept_points`, Ramer-Douglas-Peucker at
    `THIN_TOLERANCE`, 1e-4 of the span of the axes) over every column at once,
    each in units of its own span over the time: a row is left out only when
    every column is within the tolerance of the segment between the rows kept
    around it; the first and the last row, the rows of the smallest and the
    largest value of every column and every value which is not finite with its
    neighbours are kept, and a time course of fewer than `THIN_MIN_POINTS`
    (100) rows is kept whole, as the chart keeps such a line. A plot of
    several time courses of a column spans at least the span of each, so the
    rows kept for one keep it within the tolerance of that plot as well.

    Args:
        columns: the columns by name, `time` among them.

    Returns:
        Whether every row is kept.
    """
    from sbmlsim_core.chart import thinning

    time = np.asarray(columns["time"], dtype=float)
    values = [np.asarray(v, dtype=float) for c, v in columns.items() if c != "time"]
    if not values or time.size < int(thinning.THIN_MIN_POINTS):
        return np.ones(time.shape, dtype=bool)
    yu = np.vstack([_span_units(v) for v in values])
    keep = np.zeros(time.shape, dtype=bool)
    for column in values:
        finite = np.isfinite(column)
        if finite.any():
            keep[np.argmin(np.where(finite, column, np.inf))] = True
            keep[np.argmax(np.where(finite, column, -np.inf))] = True
    return np.asarray(
        thinning.kept_points(
            _span_units(time), yu, float(thinning.THIN_TOLERANCE), keep=keep
        ),
        dtype=bool,
    )


#: the most columns of a time course a measurement records, the plots of the
#: figure of its model in the published results
TIMECOURSE_COLUMNS: Final = 12


def shown_columns(
    documents: Sequence[Mapping[str, Any]],
    names: Sequence[str],
    limit: int = TIMECOURSE_COLUMNS,
) -> list[str]:
    """Get the columns of a simulation which its time courses show.

    The worst column of every agreement which failed first, then the worst
    columns of the others, then the columns in their order, `limit` at most:
    the columns where the engines differ most are always shown.

    Args:
        documents: the measurements of the simulation, one per engine and path.
        names: its columns but the time, in their order.
        limit: the most columns.

    Returns:
        The columns, in the order they are shown.
    """
    chosen: list[str] = []
    for failed in (True, False):
        for document in documents:
            for agreement in document["agreement"].values():
                if not agreement or bool(agreement["passed"]) == failed:
                    continue
                worst = agreement.get("worst")
                if worst in names and worst not in chosen:
                    chosen.append(worst)
    return (chosen + [c for c in names if c not in chosen])[:limit]


def record_timecourses(
    measured: Sequence[tuple[dict[str, Any], Mapping[str, np.ndarray] | None]],
    sbml: str | Path | None = None,
) -> None:
    """Record the time courses of the measurements of one simulation in them.

    The columns of every engine are the ones `shown_columns` chooses over all
    of them, so the time courses of the engines show the same columns, and the
    output `timecourse` of a measurement is those columns with the time first
    and the units the model states for them (`timecourse_output`); a
    measurement without a simulation records none.

    Args:
        measured: the measurements, one per engine, with the columns the
            engine simulated by name, `time` among them (`None` for none).
        sbml: the SBML file or text of the model, whose units the time
            courses carry (`native.outputs.units_of`); none without.
    """
    from sbmlsim_compare.native.outputs import units_of

    names: list[str] = []
    for _document, columns in measured:
        names.extend(c for c in columns or {} if c != "time" and c not in names)
    shown = shown_columns([d for d, _columns in measured], names)
    if not any(columns is not None and "time" in columns for _d, columns in measured):
        return
    units = units_of(sbml, ["time", *shown]) if sbml is not None else {}
    for document, columns in measured:
        if columns is None or "time" not in columns:
            continue
        kept = {c: columns[c] for c in ("time", *shown) if c in columns}
        document["outputs"] = {TIMECOURSE: timecourse_output(kept, units)}


def timecourse_output(
    columns: Mapping[str, np.ndarray], units: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Get the time course of a simulation as the output of a measurement.

    The rows are the ones `thinned_rows` keeps, every value the exact double
    of its row: the output shows the time course, while the agreements of the
    measurement are computed on every row.

    Args:
        columns: the simulated columns by name, `time` among them.
        units: the units of the columns by name, which the output carries.

    Returns:
        The output (`native.outputs.encode`), `time` first and the other
        columns in their order.
    """
    from sbmlsim_compare.native.outputs import encode

    names = ["time", *(c for c in columns if c != "time")]
    matrix = np.column_stack([np.asarray(columns[c], dtype=float) for c in names])
    return encode(names, matrix[thinned_rows(columns)], units)


@dataclass(frozen=True)
class TimecourseRun:
    """A simulation of a model.

    Attributes:
        id: the id of its measurement, unique in the corpus.
        start: the start of the simulation, in the time unit of the model.
        times: the output times, ascending, from the start on.
        preinit: the values set before the initialization, by their target
            (`[S]` the concentration of a species).
        changes: the changes at times: the times and the values by target,
            numbers in the units of the model.
        selections: the columns which are compared, `time` first; `None` the
            default selections of the model, every column the core gives.
        reference: the file the simulation is declared in, relative to the
            root of the corpus, `None` without one.
        tags: the tags of its measurement.
        uniform_steps: the declared number of equal steps from the simulation start
            to its end, when the source provides such a grid.
    """

    id: str
    start: float
    times: tuple[float, ...]
    preinit: Mapping[str, float] = field(default_factory=dict)
    changes: tuple[tuple[tuple[float, ...], Mapping[str, float]], ...] = ()
    selections: tuple[str, ...] | None = ("time",)
    reference: str | None = None
    tags: tuple[str, ...] = ()
    uniform_steps: int | None = None

    @property
    def end(self) -> float:
        """Get the end of the simulation, its last output time."""
        return float(self.times[-1])

    def simulation(self, *, explicit_times: bool = False) -> Any:
        """Get the simulation, optionally with the explicit grid of native task files."""
        from sbmlsim_compare.simulation import Change, Simulation

        steps = None if explicit_times else self.uniform_steps
        return Simulation(
            start=self.start,
            end=self.end,
            preinit_changes=dict(self.preinit),
            changes=[Change(list(t), dict(v)) for t, v in self.changes],
            times=self.times if steps is None else None,
            steps=steps,
        )

    def description(self) -> dict[str, Any]:
        """Get the simulation as a measurement records it."""
        changes: list[dict[str, Any]] = []
        if self.preinit:
            changes.append({"preinit": dict(self.preinit)})
        changes.extend(
            {"times": [float(t) for t in times], "values": dict(values)}
            for times, values in self.changes
        )
        return {
            "kind": "timecourse",
            "start": float(self.start),
            "end": self.end,
            "times": [float(t) for t in self.times],
            "points": len(self.times),
            "selections": list(self.selections or ()),
            "changes": changes,
            "tolerances": {
                "absolute": TOLERANCES["absolute_tolerance"],
                "relative": TOLERANCES["relative_tolerance"],
            },
            "reference": self.reference,
        }


@dataclass(frozen=True)
class TimecourseModel:
    """A model of a corpus and its simulations.

    Attributes:
        key: the id of the model in the corpus.
        source: the SBML file.
        root: the root of the corpus, which the files are relative to.
        runs: the simulations.
    """

    key: str
    source: Path
    root: Path
    runs: tuple[TimecourseRun, ...]


def _first_line(error: BaseException, root: Path | None = None) -> str:
    """Get the message of an error in one line, a path of the corpus relative to its root."""
    text = " ".join(str(error).split()) or type(error).__name__
    if root is not None:
        text = text.replace(f"{Path(root).resolve()}/", "").replace(f"{root}/", "")
    return f"{type(error).__name__}: {text}"[:300]


def columns_of(result: Any, selections: Sequence[str]) -> dict[str, np.ndarray]:
    """Get the selected columns of a time course by name."""
    values = np.asarray(result.values, dtype=float)
    names = list(result.columns)
    return {name: values[:, names.index(name)] for name in selections if name in names}


@dataclass(frozen=True)
class Reference:
    """The result of the engine core which the engines are compared with.

    Attributes:
        columns: the columns of the reference.
        core: the columns of the core at the tolerances of the simulation
            when the reference is the core at `REFERENCE_TOLERANCES`, `None`
            when the reference is the core at the tolerances of the
            simulation itself.
        error: the integration error of the core over its bound, the ratio
            of the agreement of `core` with the reference, `None` without a
            measured one.
    """

    columns: Mapping[str, np.ndarray]
    core: Mapping[str, np.ndarray] | None = None
    error: float | None = None


def reference_columns(
    loaded: Any, run: TimecourseRun, selections: Sequence[str]
) -> dict[str, np.ndarray]:
    """Simulate a run on the loaded model of the engine core at the tolerances of the reference.

    The settings of the model are the ones of the simulation again after it.

    Raises:
        Exception: if the core does not simulate the run at these tolerances.
    """
    from sbmlsim_compare.model.model_core import DEFAULT_SETTINGS

    simulator = backends.simulator(
        backends.CORE, **REFERENCE_TOLERANCES, maximum_num_steps=REFERENCE_STEPS
    )
    try:
        result = simulator.simulate(loaded, run.simulation())
    finally:
        loaded.set_integrator_settings(
            **TOLERANCES, maximum_num_steps=DEFAULT_SETTINGS["maximum_num_steps"]
        )
    columns = columns_of(result, selections)
    if missing := [s for s in selections if s not in columns]:
        raise ValueError(f"the columns {missing} are not simulated")
    return columns


def judged(
    reference: Reference, columns: Mapping[str, np.ndarray]
) -> tuple[dict[str, Any], str]:
    """Get the agreement of a result with the reference and its outcome, see the module.

    Args:
        reference: the reference of the run.
        columns: the columns an engine simulated.

    Returns:
        The agreement (`measurement.scaled_agreement`) and the outcome. With
        a measured error of the core the agreement also carries the
        tolerances of the reference (`reference_tolerances`), the error of
        the core over its bound (`reference_error`), the difference of the
        result beyond its bound in units of the error of the core
        (`error_multiple`, `None` within the bound and for one which is not
        finite) and whether the error explains the difference (`sensitive`).
    """
    absolute = TOLERANCES["absolute_tolerance"]
    agreement = m.scaled_agreement(reference.columns, columns, absolute)
    if not set(reference.columns) - {"time"}:
        # nothing of the model is compared, the time alone
        agreement["passed"] = False
    if reference.core is None:
        return agreement, PASS if agreement["passed"] else DIFFERS
    multiple = m.error_multiple(reference.columns, reference.core, columns, absolute)
    sensitive = (
        not agreement["passed"]
        and not agreement["missing"]
        and multiple is not None
        and multiple <= SENSITIVE_FACTOR
    )
    agreement["reference_tolerances"] = {
        "absolute": REFERENCE_TOLERANCES["absolute_tolerance"],
        "relative": REFERENCE_TOLERANCES["relative_tolerance"],
    }
    agreement["reference_error"] = reference.error
    agreement["error_multiple"] = (
        multiple if multiple is not None and np.isfinite(multiple) else None
    )
    agreement["sensitive"] = bool(sensitive)
    if agreement["passed"]:
        return agreement, PASS
    return agreement, SENSITIVE if sensitive else DIFFERS


def run_engines(
    model: TimecourseModel,
    engines: Sequence[str],
    corpus: str,
    version: str,
    timecourses: bool = False,
    finished: Callable[[Sequence[dict[str, Any]]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run the simulations of a model on engines, the engine core first.

    Args:
        model: the model.
        engines: the engines, in the order of `backends.ENGINES`.
        corpus: the corpus of the measurements.
        version: its version.
        timecourses: record the time course of every simulated run in its
            measurement (`record_timecourses`).
        finished: called with the measurements of the engines which finished
            after every engine, with their time courses, see
            `corpora.spool_writer`.

    Returns:
        A measurement per run and engine.
    """
    source = str(Path(model.source).relative_to(model.root))
    sha256 = m.file_sha256(model.source)
    size = m.model_size(model.source)
    core: dict[str, Reference | None] = {}
    documents: list[dict[str, Any]] = []
    #: the measurements of every run with the columns they simulated
    pending: dict[
        str, list[tuple[dict[str, Any], Mapping[str, np.ndarray] | None]]
    ] = {}
    for position, engine in enumerate(engines):
        if finished is not None and position:
            # the engines before this one finished
            finished(_with_timecourses(documents, pending, model.source, timecourses))

        native_models: dict[str, dict[str, Any]] = {}
        provenance: dict[str, dict[str, Any]] = {}

        def document(
            run: TimecourseRun,
            status: dict[str, Any],
            timings: Mapping[str, Any],
            against_core: dict[str, Any] | None = None,
            engine: str = engine,
            provenance: dict[str, dict[str, Any]] = provenance,
            columns: Mapping[str, np.ndarray] | None = None,
            native_models: dict[str, dict[str, Any]] = native_models,
        ) -> dict[str, Any]:
            built = m.measurement(
                corpus=corpus,
                corpus_version=version,
                model_id=run.id,
                source=source,
                sha256=sha256,
                native_models=native_models,
                simulation={**run.description(), **provenance.get(run.id, {})},
                engine=engine,
                status=status,
                timings=timings,
                agreement_core=against_core,
                tags=run.tags,
                size=size,
            )
            pending.setdefault(run.id, []).append((built, columns))
            return built

        load_timing: dict[str, Any] = {}
        try:
            if reason := backends.model_refusal(engine, size):
                raise UnsupportedModelError(reason)
            simulator = backends.simulator(engine, **TOLERANCES)
            started = time.perf_counter()
            loaded = simulator.load(str(model.source))
            load_timing["load"] = m.timing([time.perf_counter() - started], calls=1)
            if engine == backends.CORE:
                native_models[model.key] = backends.native_build(
                    loaded.planning_model()
                )
            for phase, seconds in backends.load_phases(loaded).items():
                load_timing[phase] = m.timing([seconds], calls=1)
        except Exception as err:  # the outcome of every run of the model
            code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
            for run in model.runs:
                core.setdefault(run.id, None)
                documents.append(
                    document(
                        run, m.status(code, _first_line(err, model.root), NOT_READ), {}
                    )
                )
            continue
        for run in model.runs:
            timings = dict(load_timing)
            if run.selections is not None and not set(run.selections) - {"time"}:
                if engine == backends.CORE:
                    core[run.id] = None
                documents.append(
                    document(
                        run,
                        m.status(
                            m.FAILED,
                            "the simulation selects nothing of the model but the time",
                            NOT_COMPARED,
                        ),
                        timings,
                    )
                )
                continue
            try:
                if run.selections is not None:
                    loaded.set_selections(list(run.selections))
                started = time.perf_counter()
                result = simulator.simulate(loaded, run.simulation())
                timings["simulate"] = m.timing([time.perf_counter() - started], calls=1)
                if engine == "opencor":
                    weights = backends.applied_tolerances(
                        loaded, simulator, run.simulation()
                    )
                    provenance[run.id] = {"absolute_tolerances": {"timed": weights}}
                wanted = run.selections or tuple(result.columns)
                columns = columns_of(result, wanted)
                missing = [s for s in wanted if s not in columns]
                if missing:
                    raise ValueError(f"the columns {missing} are not simulated")
            except Exception as err:  # the outcome of the run
                code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
                if engine == backends.CORE:
                    core[run.id] = None
                documents.append(
                    document(
                        run,
                        m.status(code, _first_line(err, model.root), SIMULATION_ERROR),
                        timings,
                    )
                )
                continue
            if engine == backends.CORE:
                try:
                    tight = reference_columns(loaded, run, wanted)
                except Exception as err:  # no measured error of the core
                    core[run.id] = Reference(columns)
                    reason = (
                        "no reference at tighter tolerances, "
                        f"{_first_line(err, model.root)}"
                    )
                    documents.append(
                        document(
                            run,
                            m.status(m.OK, reason[:300], PASS),
                            timings,
                            columns=columns,
                        )
                    )
                    continue
                error = m.scaled_differences(
                    tight, columns, TOLERANCES["absolute_tolerance"]
                ).ratio
                measured = Reference(
                    tight,
                    columns,
                    error if error is not None and np.isfinite(error) else None,
                )
                core[run.id] = measured
                agreement, outcome = judged(measured, columns)
                documents.append(
                    document(
                        run,
                        m.status(m.OK, outcome=outcome),
                        timings,
                        agreement,
                        columns=columns,
                    )
                )
                continue
            reference = core.get(run.id)
            if reference is None:
                documents.append(
                    document(
                        run,
                        m.status(m.OK, outcome=NO_REFERENCE),
                        timings,
                        columns=columns,
                    )
                )
                continue
            agreement, outcome = judged(reference, columns)
            documents.append(
                document(
                    run,
                    m.status(m.OK, outcome=outcome),
                    timings,
                    agreement,
                    columns=columns,
                )
            )
    if finished is not None and engines:
        finished(_with_timecourses(documents, pending, model.source, timecourses))
    if timecourses:
        for measured in pending.values():
            record_timecourses(measured, model.source)
    return documents


def _with_timecourses(
    documents: Sequence[dict[str, Any]],
    pending: Mapping[
        str, Sequence[tuple[dict[str, Any], Mapping[str, np.ndarray] | None]]
    ],
    source: str | Path,
    timecourses: bool,
) -> list[dict[str, Any]]:
    """Get copies of measurements with their time courses, the measurements left as they are.

    Args:
        documents: the measurements of the engines which finished.
        pending: the measurements of every run with their columns.
        source: the SBML of the model.
        timecourses: record the time courses.
    """
    copies = {id(d): copy.deepcopy(d) for d in documents}
    if timecourses:
        for measured in pending.values():
            record_timecourses(
                [
                    (copies[id(d)], columns)
                    for d, columns in measured
                    if id(d) in copies
                ],
                source,
            )
    return [copies[id(d)] for d in documents]


def failed_documents(
    model: TimecourseModel,
    engines: Sequence[str],
    corpus: str,
    version: str,
    message: str,
    outcome: str,
) -> list[dict[str, Any]]:
    """Get the measurements of a model which did not answer, one per run and engine."""
    source = str(Path(model.source).relative_to(model.root))
    sha256 = m.file_sha256(model.source) if Path(model.source).is_file() else None
    size = m.model_size(model.source)
    return [
        m.measurement(
            corpus=corpus,
            corpus_version=version,
            model_id=run.id,
            source=source,
            sha256=sha256,
            simulation=run.description(),
            engine=engine,
            status=m.status(m.FAILED, message, outcome),
            tags=run.tags,
            size=size,
        )
        for engine in engines
        for run in model.runs
    ]
