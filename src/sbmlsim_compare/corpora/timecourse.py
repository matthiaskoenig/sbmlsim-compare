"""The time courses of a model on every engine, compared with the engine core.

The corpora without reference values (BioModels and the complex models) share
this runner: a model (`TimecourseModel`) is an SBML file with one or more
simulations (`TimecourseRun`), each a time course at given output times with
values set before the initialization and changes at times (the doses of a
panel). Every engine loads the model once and simulates its runs in turn; the
engine core runs first and every other engine is compared with it by the
scaled measure of the benchmark (`measurement.scaled_agreement`), at the
tolerances `TOLERANCES`.

The outcome of a run, the word of its baseline:

| outcome | engine | meaning |
| --- | --- | --- |
| `pass` | the core | it simulates the run |
| `pass` | another | it simulates the run within the criterion of the core |
| `differs` | another | it simulates the run beyond the criterion of the core |
| `no_reference` | another | it simulates the run, the core does not |
| `not_read` | any | the engine does not load the model |
| `simulation_error` | any | the engine does not simulate the run |
| `not_compared` | any | the run selects nothing of the model but the time |

A comparison of the time alone does not pass either: nothing of the model is
compared.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import backends
from sbmlsim_compare import measurement as m

#: the settings of the integrator of every engine, the ones of the benchmark at
#: which the engines agree (`benchmark.TIGHT`)
TOLERANCES: Final[dict[str, float]] = {
    "absolute_tolerance": 1e-12,
    "relative_tolerance": 1e-10,
}

PASS: Final = "pass"
DIFFERS: Final = "differs"
NO_REFERENCE: Final = "no_reference"
NOT_READ: Final = "not_read"
SIMULATION_ERROR: Final = "simulation_error"
NOT_COMPARED: Final = "not_compared"


@dataclass(frozen=True)
class TimecourseRun:
    """A simulation of a model.

    Attributes:
        id: the id of its measurement, unique in the corpus.
        start: the start of the simulation, in the time unit of the model.
        times: the output times, ascending, from the start on.
        preinit: the values set before the initialization, by their target
            (`[S]` the concentration of a species).
        changes: the changes at times: the times and the values by target, a
            number or a formula of the state before the change.
        selections: the columns which are compared, `time` first; `None` the
            default selections of the model, every column the core gives.
        reference: the file the simulation is declared in, relative to the
            root of the corpus, `None` without one.
        tags: the tags of its measurement.
    """

    id: str
    start: float
    times: tuple[float, ...]
    preinit: Mapping[str, float] = field(default_factory=dict)
    changes: tuple[tuple[tuple[float, ...], Mapping[str, float | str]], ...] = ()
    selections: tuple[str, ...] | None = ("time",)
    reference: str | None = None
    tags: tuple[str, ...] = ()

    @property
    def end(self) -> float:
        """Get the end of the simulation, its last output time."""
        return float(self.times[-1])

    def simulation(self) -> Any:
        """Get the simulation of sbmlsim."""
        from sbmlsim.simulation import Change, Simulation

        return Simulation(
            start=self.start,
            end=self.end,
            preinit_changes=dict(self.preinit),
            changes=[Change(list(t), dict(v)) for t, v in self.changes],
            times=list(self.times),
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


def run_engines(
    model: TimecourseModel,
    engines: Sequence[str],
    corpus: str,
    version: str,
) -> list[dict[str, Any]]:
    """Run the simulations of a model on engines, the engine core first.

    Args:
        model: the model.
        engines: the engines, in the order of `backends.ENGINES`.
        corpus: the corpus of the measurements.
        version: its version.

    Returns:
        A measurement per run and engine.
    """
    source = str(Path(model.source).relative_to(model.root))
    sha256 = m.file_sha256(model.source)
    core: dict[str, dict[str, np.ndarray] | None] = {}
    documents: list[dict[str, Any]] = []
    for engine in engines:

        def document(
            run: TimecourseRun,
            status: dict[str, Any],
            timings: Mapping[str, Any],
            against_core: dict[str, Any] | None = None,
            engine: str = engine,
        ) -> dict[str, Any]:
            return m.measurement(
                corpus=corpus,
                corpus_version=version,
                model_id=run.id,
                source=source,
                sha256=sha256,
                simulation=run.description(),
                engine=engine,
                status=status,
                timings=timings,
                agreement_core=against_core,
                tags=run.tags,
            )

        load_timing: dict[str, Any] = {}
        try:
            simulator = backends.simulator(engine, n_workers=1, **TOLERANCES)
            started = time.perf_counter()
            loaded = simulator.load(str(model.source))
            load_timing["load"] = m.timing([time.perf_counter() - started], calls=1)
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
                core[run.id] = columns
                documents.append(document(run, m.status(m.OK, outcome=PASS), timings))
                continue
            reference = core.get(run.id)
            if reference is None:
                documents.append(
                    document(run, m.status(m.OK, outcome=NO_REFERENCE), timings)
                )
                continue
            agreement = m.scaled_agreement(
                reference, columns, TOLERANCES["absolute_tolerance"]
            )
            if not set(reference) - {"time"}:
                # nothing of the model is compared, the time alone
                agreement["passed"] = False
            documents.append(
                document(
                    run,
                    m.status(m.OK, outcome=PASS if agreement["passed"] else DIFFERS),
                    timings,
                    agreement,
                )
            )
    return documents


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
        )
        for engine in engines
        for run in model.runs
    ]
