"""The semantic cases of the SBML Test Suite on every engine.

The suite is pinned to a commit (`SUITE_COMMIT`) and its directory
`cases/semantic` is unpacked into the cache of the corpus
(`~/.cache/sbmlsim-compare/sbml-testsuite/<commit>`, or the directory of
`SBMLSIM_COMPARE_SBML_TESTSUITE`). Only the timecourse cases are run, each in
its newest level 3 encoding, a case without one converted to level 3 version
2 with libsbml.

A case is simulated from its start to its end in its steps, at absolute and
relative tolerances of 1e-12, with the selections of its variables (`[S]` for
a variable compared as a concentration), the engine core through the bindings
of sbmlsim-core and roadrunner, COPASI, AMICI and OpenCOR through the
executors of the package, on the plans sbmlsim-core compiles. roadrunner
integrates with `variable_step_size=False` and its generator of the order of
simultaneous events seeded before every simulation. The result is compared
with the expected results of the case by the criterion of the suite,
`|c - u| <= absolute + relative |c|` with the tolerances of the case, and
with the result of the engine core by the scaled difference of the benchmark.
A case which passes runs through the repeat check (`repeat_check`): the same
simulation again, the simulation after one of half its duration and a steady
state against the one of a fresh model must give the first results bitwise
(`repeat`, the difference its message), a case of random event execution
within its tolerances.

The outcome of a case: `pass`, `tolerance`, `not_read`, `simulation_error`,
`missing_variable`, `repeat` and `not_converted`; the baseline of an engine is
the outcome of every case.
"""

from __future__ import annotations

import copy
import csv
import logging
import re
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m
from sbmlsim_compare.corpora.cache import corpus_path, fetch_archive
from sbmlsim_compare.simulation import Simulation, SteadyState

logger = logging.getLogger(__name__)

#: the name of the corpus
CORPUS: Final[str] = "sbml-testsuite"

#: the commit of the suite
SUITE_COMMIT: Final[str] = "bbcbc80c4daec79fea301299f981746408a1742b"

#: the archive of a commit of the suite
SUITE_URL: Final[str] = (
    "https://github.com/sbmlteam/sbml-test-suite/archive/{commit}.zip"
)

#: the directory of the semantic cases in the archive
CASES_DIR: Final[str] = "cases/semantic"

#: the environment variable which points at the semantic cases instead
PATH_VARIABLE: Final[str] = "SBMLSIM_COMPARE_SBML_TESTSUITE"

#: the tolerances of the integration, tighter than those the cases compare with
INTEGRATOR_TOLERANCE: Final[float] = 1e-12

#: the encodings of a case, newest first
ENCODINGS: Final[tuple[str, ...]] = (
    "l3v2",
    "l3v1",
    "l2v5",
    "l2v4",
    "l2v3",
    "l2v2",
    "l2v1",
    "l1v2",
)

#: the outcomes of a case
PASS = "pass"
TOLERANCE = "tolerance"
NOT_READ = "not_read"
SIMULATION_ERROR = "simulation_error"
MISSING_VARIABLE = "missing_variable"
REPEAT = "repeat"
NOT_CONVERTED = "not_converted"

#: the test tag of the cases whose simultaneous events of equal priority are
#: executed in a random order, which the repeat check allows for
RANDOM_EVENT_EXECUTION: Final[str] = "RandomEventExecution"

#: the keys of `NNNNN-model.m` which are read
_TAG_PATTERN = re.compile(r"^(componentTags|testTags):(.*)$", re.MULTILINE)


def _split(value: str) -> list[str]:
    """Split a comma separated value of a file of a case."""
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Case:
    """A timecourse case of the semantic suite.

    Attributes:
        cid: the id of the case, its directory, e.g. `00001`.
        path: the directory of the case.
        model_file: the newest encoding of its model the suite ships.
        start: the start of the simulation.
        duration: its duration.
        steps: its output intervals.
        variables: the variables compared, without the time.
        concentration: the variables compared as a concentration.
        absolute: the absolute tolerance of the comparison.
        relative: the relative tolerance of the comparison.
        tags: the component and test tags of the case.
    """

    cid: str
    path: Path
    model_file: Path
    start: float
    duration: float
    steps: int
    variables: list[str]
    concentration: list[str]
    absolute: float
    relative: float
    tags: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def read(cls, path: Path) -> Case | None:
        """Read a case from its directory, `None` for one which is no timecourse."""
        cid = path.name
        settings_file = path / f"{cid}-settings.txt"
        if not settings_file.is_file():
            return None
        settings: dict[str, str] = {}
        for line in settings_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition(":")
            if sep:
                settings[key.strip()] = value.strip()
        if not settings.get("duration"):
            return None
        model_file = next(
            (
                path / f"{cid}-sbml-{encoding}.xml"
                for encoding in ENCODINGS
                if (path / f"{cid}-sbml-{encoding}.xml").is_file()
            ),
            None,
        )
        if model_file is None:
            return None
        description = path / f"{cid}-model.m"
        tags: set[str] = set()
        if description.is_file():
            text = description.read_text(encoding="utf-8", errors="replace")
            for _, value in _TAG_PATTERN.findall(text):
                tags |= set(_split(value))
        return cls(
            cid=cid,
            path=path,
            model_file=model_file,
            start=float(settings.get("start") or 0.0),
            duration=float(settings["duration"]),
            steps=int(settings.get("steps") or 0),
            variables=_split(settings.get("variables", "")),
            concentration=_split(settings.get("concentration", "")),
            absolute=float(settings.get("absolute") or 1e-9),
            relative=float(settings.get("relative") or 1e-6),
            tags=frozenset(tags),
        )

    @property
    def selections(self) -> list[str]:
        """Get the selections of the case: the time and the compared variables."""
        concentration = set(self.concentration)
        return [
            "time",
            *(f"[{v}]" if v in concentration else v for v in self.variables),
        ]

    def simulation(
        self, fraction: float = 1.0, steady_state: bool = False
    ) -> Simulation:
        """Get the simulation of the case, or of a part of its duration.

        Args:
            fraction: the part of its duration, with as many of its steps.
            steady_state: integrate to a steady state before it, for at most
                the duration of the case; one which is not reached raises.
        """
        return Simulation(
            start=self.start,
            end=self.start + self.duration * fraction,
            steps=max(1, round(self.steps * fraction)),
            presimulation=SteadyState(max_time=self.duration) if steady_state else None,
        )

    def expected(self) -> dict[str, np.ndarray]:
        """Get the expected results by variable, matched by position (the header is not trusted).

        Raises:
            ValueError: if the results do not have one column per variable.
        """
        path = self.path / f"{self.cid}-results.csv"
        with path.open(encoding="utf-8", newline="") as file:
            rows = [row for row in csv.reader(file) if any(c.strip() for c in row)]
        header, body = rows[0], rows[1:]
        if len(header) != len(self.variables) + 1:
            raise ValueError(
                f"Case '{self.cid}' compares {len(self.variables)} variables and "
                f"its results have {len(header)} columns."
            )
        # a row may end before its last column, whose value is then missing
        values = np.full((len(body), len(header)), np.nan)
        for i, row in enumerate(body):
            for k, cell in enumerate(row[: len(header)]):
                if cell.strip():
                    values[i, k] = float(cell)
        return {variable: values[:, k + 1] for k, variable in enumerate(self.variables)}

    def sbml(self) -> tuple[Path | str, str]:
        """Get the model of the case in level 3 and the conversion error.

        Returns:
            The file of a level 3 encoding, which a hierarchical model resolves
            its external model definitions against, else the SBML converted to
            level 3 version 2, and the reason libsbml could not convert it,
            empty when it could.
        """
        from sbmlsim_compare.model.model_engine import to_level3

        if "-sbml-l3" in self.model_file.name:
            return self.model_file, ""
        text = self.model_file.read_text(encoding="utf-8")
        try:
            return to_level3(text, self.cid), ""
        except ValueError as err:
            return text, str(err)


def suite_path(commit: str = SUITE_COMMIT) -> Path:
    """Get the directory of the semantic cases of a commit, in the cache or of the variable."""
    return corpus_path(CORPUS, commit, PATH_VARIABLE)


def fetch(commit: str = SUITE_COMMIT) -> Path:
    """Get the semantic cases of a commit, downloading them into the cache once."""
    path = suite_path(commit)
    if path.is_dir():
        return path
    return fetch_archive(SUITE_URL.format(commit=commit), path, members=CASES_DIR)


def cases(root: Path, ids: Sequence[str] | None = None) -> Iterator[Case]:
    """Get the timecourse cases of a directory, in the order of their ids.

    Args:
        root: the directory of the semantic cases.
        ids: the ids of the cases, all of them without.
    """
    selected = set(ids) if ids else None
    for path in sorted(p for p in root.iterdir() if p.is_dir() and p.name.isdigit()):
        if selected is not None and path.name not in selected:
            continue
        case = Case.read(path)
        if case is not None:
            yield case


def _columns(case: Case, result: Any) -> dict[str, np.ndarray]:
    """Get the simulated variables of a case by position after the time."""
    values = np.asarray(result.values, dtype=float)
    return {
        variable: values[:, k + 1]
        for k, variable in enumerate(case.variables)
        if k + 1 < values.shape[1]
    }


def _difference(first: Any, second: Any, what: str) -> str:
    """Describe how a later simulation differs from the first, bitwise; empty when equal.

    The description says how many values
    differ and the largest difference, its column, time and values.
    """
    a = np.asarray(first.values, dtype=float)
    b = np.asarray(second.values, dtype=float)
    if list(first.columns) != list(second.columns) or a.shape != b.shape:
        return f"{what} has the shape {b.shape} and not {a.shape} of the first"
    differ = ~((a == b) | (np.isnan(a) & np.isnan(b)))
    if not differ.any():
        return ""
    worst = int(np.argmax(np.where(differ, np.abs(a - b), -1.0).ravel()))
    row, col = divmod(worst, a.shape[1])
    return (
        f"{what} differs from the first in {int(differ.sum())} values, at most "
        f"{abs(a[row, col] - b[row, col]):.3g} in '{list(first.columns)[col]}' at "
        f"the time {a[row, 0]:g} ({a[row, col]!r} and {b[row, col]!r})"
    )


def _seed(model: Any) -> None:
    """Seed the order of simultaneous events of roadrunner, nothing for another engine."""
    from sbmlsim_compare.model.model_roadrunner import RoadrunnerSBMLModel

    if isinstance(model, RoadrunnerSBMLModel):
        model.r_loaded.setSeed(1, False)


def _first_line(error: BaseException) -> str:
    """Get the message of an error on one line, at most 300 characters.

    The lines of a message are joined, since the first line of some engines
    is a header only (COPASI: `COPASI reports errors on the model ...:
    >EXCEPTION <time><` and the error on the next line).
    """
    text = " ".join(str(error).split())
    return (text or type(error).__name__)[:300]


@dataclass
class CaseRun:
    """A case simulated by one engine.

    Attributes:
        document: the measurement.
        columns: the simulated variables, `None` without a simulation.
        time: the output times of the simulation, `None` without one.
    """

    document: dict[str, Any]
    columns: dict[str, np.ndarray] | None = None
    time: np.ndarray | None = None


def run_case(
    case: Case,
    engine: str,
    root: Path,
    core: dict[str, np.ndarray] | None = None,
    commit: str = SUITE_COMMIT,
) -> CaseRun:
    """Run a case on an engine and measure it.

    Args:
        case: the case.
        engine: the engine.
        root: the directory of the semantic cases, which the files of the
            measurement are relative to.
        core: the variables the engine core simulated, which the agreement
            with the core is measured against.
        commit: the commit of the suite.

    Returns:
        The measurement and the simulated variables.
    """
    simulation = _simulation_of(case, root)
    size = m.model_size(case.model_file)
    timings: dict[str, dict[str, Any]] = {}

    native_models: dict[str, dict[str, Any]] = {}

    def document(
        status: dict[str, Any],
        reference: dict[str, Any] | None = None,
        against_core: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return m.measurement(
            corpus=CORPUS,
            corpus_version=commit,
            model_id=case.cid,
            source=str(case.model_file.relative_to(root)),
            sha256=m.file_sha256(case.model_file),
            simulation=simulation,
            native_models=native_models,
            engine=engine,
            status=status,
            timings=timings,
            agreement_core=against_core,
            agreement_reference=reference,
            tags=case.tags,
            size=size,
        )

    if reason := backends.model_refusal(engine, size):
        return CaseRun(document(m.status(m.UNSUPPORTED, reason, NOT_READ)))
    sbml, conversion_error = case.sbml()
    if conversion_error:
        return CaseRun(
            document(m.status(m.FAILED, conversion_error[:300], NOT_CONVERTED))
        )
    settings: dict[str, Any] = {
        "absolute_tolerance": INTEGRATOR_TOLERANCE,
        "relative_tolerance": INTEGRATOR_TOLERANCE,
        "variable_step_size": False,
    }
    try:
        simulator = backends.simulator(engine, **settings)
        started = time.perf_counter()
        model = simulator.load(sbml)
        timings["load"] = m.timing([time.perf_counter() - started], calls=1)
        if engine == backends.CORE:
            native_models[case.cid] = backends.native_build(model.planning_model())
        for phase, seconds in backends.load_phases(model).items():
            timings[phase] = m.timing([seconds], calls=1)
    except Exception as err:  # every failure is the outcome of the case
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        return CaseRun(document(m.status(code, _first_line(err), NOT_READ)))

    try:
        model.set_selections(case.selections)
        _seed(model)
        started = time.perf_counter()
        observed = simulator.simulate(model, case.simulation())
        timings["simulate"] = m.timing([time.perf_counter() - started], calls=1)
    except Exception as err:  # every failure is the outcome of the case
        code = m.UNSUPPORTED if backends.is_unsupported(err) else m.FAILED
        return CaseRun(document(m.status(code, _first_line(err), SIMULATION_ERROR)))

    if engine == "opencor":
        simulation["absolute_tolerances"] = {
            "timed": backends.applied_tolerances(model, simulator, case.simulation())
        }
    columns = _columns(case, observed)
    times = np.asarray(observed.values, dtype=float)[:, 0]
    expected = case.expected()
    reference = m.pointwise_agreement(expected, columns, case.absolute, case.relative)
    against_core = (
        m.scaled_agreement(core, columns, INTEGRATOR_TOLERANCE)
        if core is not None and engine != backends.CORE
        else None
    )
    missing = [v for v in case.variables if v not in columns]
    if missing or any(columns[v].size != expected[v].size for v in columns):
        message = f"variables not simulated: {', '.join(missing) or 'the points'}"
        return CaseRun(
            document(
                m.status(m.FAILED, message, MISSING_VARIABLE), reference, against_core
            ),
            columns,
            times,
        )
    if not reference["passed"]:
        return CaseRun(
            document(m.status(m.OK, outcome=TOLERANCE), reference, against_core),
            columns,
            times,
        )

    try:
        difference = repeat_check(case, simulator, model, observed, sbml)
    except Exception as err:  # a failed repetition is the outcome of the case
        difference = f"a simulation of the loaded model after the first failed: {_first_line(err)}"
    if difference:
        return CaseRun(
            document(m.status(m.OK, difference[:300], REPEAT), reference, against_core),
            columns,
            times,
        )
    return CaseRun(
        document(m.status(m.OK, outcome=PASS), reference, against_core),
        columns,
        times,
    )


def _steady_state(case: Case, simulator: Any, model: Any) -> Any:
    """Simulate a case after a steady state, the result or the name of its error."""
    _seed(model)
    try:
        return simulator.simulate(model, case.simulation(steady_state=True))
    except Exception as err:  # the error is compared with the one of a fresh model
        return type(err).__name__


def repeat_check(
    case: Case, simulator: Any, model: Any, first: Any, source: Path | str
) -> str:
    """Simulate a case again on its loaded model and describe what differs.

    The repeat check, after a first
    simulation which passed:

    1. the same simulation again;
    2. a simulation of half the duration, then the simulation of the case;
    3. the simulation with a steady state before it, compared with that
       simulation of a fresh model; both may fail to reach a steady state,
       then with the same error.

    Each must equal the first bitwise. The generator of the order of
    simultaneous events of roadrunner is seeded before every simulation. A
    case of random event execution (the test tag `RandomEventExecution`) is
    compared with its expected results in 2 and within the tolerances of the
    case in 3 instead.

    Args:
        case: the case.
        simulator: the simulator of the case.
        model: the loaded model, simulated once.
        first: the first simulation.
        source: the model as it was loaded, for the fresh model of 3.

    Returns:
        An empty string, or what differs.
    """
    random = RANDOM_EVENT_EXECUTION in case.tags

    _seed(model)
    second = simulator.simulate(model, case.simulation())
    difference = _difference(first, second, "the second simulation of the loaded model")
    if difference:
        return difference

    simulator.simulate(model, case.simulation(fraction=0.5))
    _seed(model)
    third = simulator.simulate(model, case.simulation())
    difference = _difference(
        first, third, "a simulation of the loaded model after a shorter one"
    )
    if difference and not (
        random
        and m.pointwise_agreement(
            case.expected(), _columns(case, third), case.absolute, case.relative
        )["passed"]
    ):
        return difference

    fresh = simulator.load(source)
    fresh.set_selections(case.selections)
    expected = _steady_state(case, simulator, fresh)
    observed = _steady_state(case, simulator, model)
    what = "a steady state after the simulations of the loaded model"
    if isinstance(expected, str) or isinstance(observed, str):
        if expected != observed:
            reference = expected if isinstance(expected, str) else "results"
            got = observed if isinstance(observed, str) else "results"
            return f"{what} gives {got}, a steady state of a fresh model {reference}"
        return ""
    difference = _difference(expected, observed, what)
    if difference and random:
        a = np.asarray(expected.values, dtype=float)
        b = np.asarray(observed.values, dtype=float)
        if a.shape == b.shape:
            with np.errstate(invalid="ignore"):
                agree = (np.abs(a - b) <= case.absolute + case.relative * np.abs(a)) | (
                    np.isnan(a) & np.isnan(b)
                )
            if np.all(agree):
                return ""
    return difference


def _simulation_of(case: Case, root: Path) -> dict[str, Any]:
    """Get the simulation of a case as a measurement records it."""
    return {
        "kind": "timecourse",
        "start": case.start,
        "end": case.start + case.duration,
        "steps": case.steps,
        "selections": case.selections,
        "tolerances": {
            "absolute": INTEGRATOR_TOLERANCE,
            "relative": INTEGRATOR_TOLERANCE,
        },
        "reference": str((case.path / f"{case.cid}-settings.txt").relative_to(root)),
    }


def failed_documents(
    case: Case,
    engines: Sequence[str],
    root: Path,
    message: str,
    outcome: str,
    commit: str = SUITE_COMMIT,
) -> list[dict[str, Any]]:
    """Get the measurements of a case which did not answer, one per engine.

    Args:
        case: the case.
        engines: the engines.
        root: the directory of the semantic cases.
        message: why the case did not answer, e.g. its time limit.
        outcome: the outcome, e.g. `time_limit`.
        commit: the commit of the suite.
    """
    return [
        m.measurement(
            corpus=CORPUS,
            corpus_version=commit,
            model_id=case.cid,
            source=str(case.model_file.relative_to(root)),
            sha256=m.file_sha256(case.model_file),
            simulation=_simulation_of(case, root),
            engine=engine,
            status=m.status(m.FAILED, message, outcome),
            tags=case.tags,
            size=m.model_size(case.model_file),
        )
        for engine in engines
    ]


def run_engines(
    case: Case,
    engines: Sequence[str],
    root: Path,
    commit: str = SUITE_COMMIT,
    timecourses: bool = False,
    finished: Callable[[Sequence[dict[str, Any]]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run a case on engines, the engine core first so the others are compared with it.

    Args:
        case: the case.
        engines: the engines, in the order of `backends.ENGINES`.
        root: the directory of the semantic cases.
        commit: the commit of the suite.
        timecourses: record the time course of every simulated case in its
            measurement (`timecourse.record_timecourses`).
        finished: called with the measurements of the engines which finished
            after every engine, with their time courses, see
            `corpora.spool_writer`.

    Returns:
        The measurements, one per engine.
    """
    core: dict[str, np.ndarray] | None = None
    runs: list[CaseRun] = []
    for engine in engines:
        run = run_case(case, engine, root, core=core, commit=commit)
        if engine == backends.CORE:
            core = run.columns
        runs.append(run)
        if finished is not None:
            finished(_documents(case, runs, timecourses, copied=True))
    return _documents(case, runs, timecourses)


def _documents(
    case: Case, runs: Sequence[CaseRun], timecourses: bool, copied: bool = False
) -> list[dict[str, Any]]:
    """Get the measurements of the runs of a case, with their time courses.

    Args:
        case: the case.
        runs: its runs, one per engine.
        timecourses: record the time courses in the measurements.
        copied: record them in copies of the measurements, which leaves the
            measurements of the runs as they are.
    """
    documents = [copy.deepcopy(r.document) if copied else r.document for r in runs]
    if timecourses:
        from sbmlsim_compare.corpora.timecourse import record_timecourses

        sbml, _error = case.sbml()
        record_timecourses(
            [
                (
                    document,
                    None
                    if run.columns is None or run.time is None
                    else {"time": run.time, **run.columns},
                )
                for document, run in zip(documents, runs, strict=True)
            ],
            sbml,
        )
    return documents
