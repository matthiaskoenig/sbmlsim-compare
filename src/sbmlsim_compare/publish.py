"""The published results of a run of the corpora or of the benchmark: the data of the dashboard.

A run of the workflow `corpora` (on demand) measures every corpus on
every engine and path, a run of the workflow `benchmark` the speed of the
engines on the benchmark machine (the kind `benchmark` of a run, `RUN_KINDS`),
on their releases or on the heads of their development branches (its
`channel`, `CHANNELS`);
`publish` turns its measurement JSON into the files the dashboard reads, one
directory per run on the branch `results` of the repository, which the
deployment of the documentation serves under `results/`:

```text
index.json                              every run, with its pass counts (`compareindex/1`)
runs/<UTC date>-<run id>/run.json       the run: versions, corpora, sizes (`comparerun/1`)
runs/<...>/summary/<dataset>.json       a row per model, engine and path (`comparesummary/1`)
runs/<...>/models/<dataset>/<key>.json  a model in detail, with its time courses (`comparemodel/1`)
```

A dataset is a corpus of the corpora runners (`sbml-testsuite`, ...) or of the
native benchmark (`native-<corpus>`, a measurement with a `task`), so the
Python path of a model in a corpus run and in the native benchmark, which
simulate different things, stay apart. The summary of a dataset is compact,
a header of columns and a row per measurement: the status, the result, the
criterion values of every agreement and the median of every phase, and per
model its size (`model_sizes`, the counts of its SBML a measurement records,
which the timing plots of the dashboard draw the phases over). The file
of a model has every measurement of the model in full but its outputs, and
its time courses (`timecourses_of`): the columns its figure plots
(`MAX_PLOTS` at most, the columns of the largest differences first) with the
line of every engine and path, thinned per plot by the thinning of the charts
of sbmlsim-core (`kept_points`, at `THIN_TOLERANCE`, 1e-4 of the span of the
axes of the plot) and stored as integers in steps of a power of ten of at
most `RESOLUTION` (1e-5) of the span of their axis, a tenth of the tolerance
of the thinning, each the difference to the one before it, so a page fetches
the file when the model is opened and stays light. The dashboard draws them
as one `figure/1` spec with the renderer of sbmlsim-core.

The models of the latest `KEEP_MODELS` runs are published; an older run
keeps its `run.json` and its summaries, which every run keeps for good.

The result of a measurement is the outcome of its corpus, the word of its
baseline (`pass`, `differs`, `not_read`, ...); the native benchmark and the
Python benchmark of the engines record none, so a measurement of them which
ran is `pass` when every agreement it carries passed, `unstable` when an
agreement which failed is listed as unstable by its baseline
(`agreement.<name>.unstable`, the reason, which is its message), and `differs`
otherwise.

Every row of a summary also has the phases of the comparison of the engines,
`p:<phase>` (compile, load, simulate and the sums load + simulate and compile
+ load + simulate, `sbmlsim_compare.timings`), each the sum of the medians of
the measured phases it is defined by, not measured as one, and the summary
their definitions for every engine and path, the times relative to sbmlsim-core
through Python and the trend of every phase over the size of the models
(`phases`, `timing_phases`). The `run.json` of a run of two corpora or more
has the same comparison over all of them together (`pooled`, `pooled_phases`),
which the dashboard opens on: a model of several corpora is a task of each, and
its time is relative to the reference on the same task.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import shutil
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import numpy as np

from sbmlsim_compare import benchmark
from sbmlsim_compare import measurement as m
from sbmlsim_compare import stack as stack_
from sbmlsim_compare import timings as tp
from sbmlsim_compare.backends import ENGINES
from sbmlsim_compare.corpora.timecourse import TIMECOURSE_COLUMNS, shown_columns
from sbmlsim_compare.machine import parse_cpus

#: the contracts of the published files
INDEX_CONTRACT: Final = "compareindex/1"
RUN_CONTRACT: Final = "comparerun/1"
SUMMARY_CONTRACT: Final = "comparesummary/1"
MODEL_CONTRACT: Final = "comparemodel/1"

#: the kinds of a run: of the corpora (the hosted runners) and of the
#: speed benchmarks (the benchmark machine, `.github/workflows/benchmark.yml`)
RUN_KINDS: Final = ("corpora", "benchmark")

#: the engines of a run of the benchmark (`channel` of its `run.json` and of its
#: entry of the index): the newest release of every engine, the headline of the
#: benchmark and of the runs, or the heads of their development branches
#: built from source (`scripts/benchmark/run.sh`, `BENCHMARK_ENGINES`), which
#: the dashboard shows next to the latest run of the releases
CHANNELS: Final = m.CHANNELS

#: the file of every run at the root of the published results
INDEX_FILE: Final = "index.json"

#: the directory of the runs
RUNS_DIR: Final = "runs"

#: the most plots of the figure of a model, the columns a corpus run records
MAX_PLOTS: Final = TIMECOURSE_COLUMNS

#: the finest step of the values of a time course as a share of the span of
#: their axis, a tenth of the tolerance of the thinning
RESOLUTION: Final = 1e-5

#: the runs whose models are published, the latest ones
KEEP_MODELS: Final = 8

#: the hex digits of the file of a model, of the sha256 of its id
KEY_DIGITS: Final = 16

#: the output of a measurement a figure shows, the first one it has: the time
#: course of a corpus run, the simulation `agreement` of the native benchmark
#: (atol 1e-12, where the engines agree), else its timed simulation
FIGURE_OUTPUTS: Final[tuple[str, ...]] = ("timecourse", "agreement", "timed")

#: the phases in the order of the tables, others after them by name
PHASES: Final[tuple[str, ...]] = (
    "load",
    "first_compile",
    "compile",
    "instantiate",
    "runtime",
    "simulate",
    "scan_serial",
    "scan_parallel",
)

#: the columns of a summary, `t:<phase>` the median of a phase after them
SUMMARY_COLUMNS: Final[tuple[str, ...]] = (
    "model",
    "engine",
    "path",
    "code",
    "result",
    "message",
    "core_rel",
    "core_abs",
    "core_worst",
    "core_passed",
    "reference_rel",
    "reference_abs",
    "reference_worst",
    "reference_passed",
    "python_rel",
    "python_abs",
    "python_worst",
    "python_passed",
    "opencor_timed_equivalent",
    "integrator_backend",
    "model_backend",
)

#: the agreements of a measurement in the order of the columns
AGREEMENTS: Final[tuple[str, ...]] = ("core", "reference", "python")

#: the runners of `measurement.runner`, as the note of the timings names them
RUNNERS: Final[dict[str, str]] = {
    "github-hosted": "the shared runners of GitHub Actions",
    "github-self-hosted": "self-hosted runners of GitHub Actions",
    "local": "a local machine",
}


def timings_note_of(machines: Sequence[Mapping[str, Any]]) -> str:
    """Get what a run says of its timings: the runners of its measurements.

    Args:
        machines: the machines of the measurements of the run, as `run.json`
            lists them; a machine which names no runner (a native path, a
            measurement written before the runner was recorded) is left out
            when another names one.

    Returns:
        The note, which names the runners with their CPUs.
    """
    cpus: dict[str, set[int]] = defaultdict(set)
    for machine in machines:
        if machine.get("runner"):
            cpus[str(machine["runner"])].add(int(machine.get("cpus") or 0))
    if not cpus:
        where = "machines whose measurements do not name the runner"
    else:
        named = []
        for runner, counts in sorted(cpus.items()):
            known = sorted(c for c in counts if c)
            text = RUNNERS.get(runner, runner)
            if known:
                text += f" ({' or '.join(str(c) for c in known)} CPUs)"
            named.append(text)
        where = " and ".join(named)
    named = [machine for machine in machines if machine.get("runner")]
    pinned = [
        str(machine["affinity"])
        for machine in named
        if machine.get("affinity")
        and len(parse_cpus(str(machine["affinity"]))) < int(machine.get("cpus") or 0)
    ]
    if named and len(pinned) == len(named):
        return (
            f"The timings are measured on {where}, pinned to the CPUs "
            f"{' or '.join(sorted(set(pinned)))}."
        )
    return (
        f"The timings are provisional. The measurements on {where} do not all "
        "record a restricted CPU affinity."
    )


#: what a dataset says of itself, by its id
DATASET_NOTES: Final[dict[str, str]] = {
    "native-biomodels": (
        "BioModels has no baseline of the C++ path yet: the agreement of the "
        "C++ path with the engine core on BioModels is new in every run until "
        "a run writes its baseline (baselines/native)."
    ),
    "petab-testsuite": "A PEtab problem has no time course: its values are the "
    "simulations of its measurements and its log-likelihood.",
    "petab-benchmark": "A PEtab problem has no time course: its values are the "
    "simulations of its measurements and its log-likelihood.",
}

#: the note of a corpus of the sweep over the output times, which names its
#: count; the counts are datasets of their own, so a model measured at eight
#: counts is eight entries and no count drops another
SWEEP_NOTE: Final[str] = (
    "The models of the benchmark simulated on {points} output times, the "
    "timed simulation alone: the sweep over the output times says how an "
    "engine scales with the output and measures no load, no compilation and "
    "no scan, which depend on other things. The 101 output times of the "
    "benchmark stay in the `benchmark` dataset, so its history is unchanged."
)


def dataset_of(document: Mapping[str, Any]) -> str:
    """Get the dataset of a measurement: its corpus, `native-<corpus>` for the native benchmark."""
    corpus = str(document["corpus"]["name"])
    return f"native-{corpus}" if "task" in document else corpus


def model_key(model_id: str) -> str:
    """Get the name of the file of a model, the first hex digits of the sha256 of its id."""
    return hashlib.sha256(model_id.encode("utf-8")).hexdigest()[:KEY_DIGITS]


def result_of(document: Mapping[str, Any]) -> str:
    """Get the result of a measurement, see the module."""
    status = document["status"]
    if "task" not in document and (status.get("outcome") or status["code"] != m.OK):
        return str(status.get("outcome") or status["code"])
    if status["code"] != m.OK:
        return str(status.get("outcome") or status["code"])
    agreements = [a for a in document["agreement"].values() if a]
    if all(a["passed"] for a in agreements):
        return "pass"
    if any(not a["passed"] and a.get("unstable") for a in agreements):
        return "unstable"
    return "differs"


def message_of(document: Mapping[str, Any]) -> str | None:
    """Get the message of a measurement: of its status, else why an agreement is unstable."""
    message = document["status"].get("message")
    if message:
        return str(message)
    reasons = [
        f"{name} unstable: {a['unstable']}"
        for name, a in document.get("agreement", {}).items()
        if a and not a["passed"] and a.get("unstable")
    ]
    return "; ".join(reasons) or None


def _number(value: Any) -> float | None:
    """Get a finite number, `None` for one which is not."""
    if value is None or isinstance(value, bool):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _ordered_phases(phases: Iterable[str]) -> list[str]:
    """Get phases in the order of `PHASES`, others after them by name."""
    found = set(phases)
    return [p for p in PHASES if p in found] + sorted(found - set(PHASES))


def _sort_key(engine: str, path: str) -> tuple[int, int, int]:
    """Get the order of an engine and the path of a row (`measurement.row_path`) in the tables."""
    order = list(ENGINES)
    return (order.index(engine) if engine in order else len(order), *m.path_order(path))


@dataclass
class _Entry:
    """A measurement found in the inputs, without its outputs."""

    file: Path
    dataset: str
    corpus: str
    version: str
    model: str
    engine: str
    path: str
    row: dict[str, Any]
    sha256: str | None = None
    sbml_sources: tuple[str, ...] = ()
    size: dict[str, int] | None = None
    measured: dict[str, Any] | None = None


@dataclass
class _Found:
    """The measurements of the inputs, the first of a model, engine and path."""

    entries: dict[tuple[str, str, str, str], _Entry] = field(default_factory=dict)
    duplicates: int = 0
    unreadable: list[str] = field(default_factory=list)
    packages: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    engines: dict[tuple[str, str], set[str]] = field(
        default_factory=lambda: defaultdict(set)
    )
    machines: Counter[str] = field(default_factory=Counter)
    pythons: set[str] = field(default_factory=set)
    created: list[str] = field(default_factory=list)
    stack: stack_.Collector = field(default_factory=stack_.Collector)


def _files(inputs: Sequence[Path]) -> Iterable[Path]:
    """Get the JSON files of the inputs, every directory once, in the order given."""
    seen: set[Path] = set()
    for given in inputs:
        root = Path(given).resolve()
        if root in seen:
            continue
        seen.add(root)
        yield from (sorted(root.rglob("*.json")) if root.is_dir() else [root])


def _opencor_timed_equivalent(document: Mapping[str, Any]) -> bool | None:
    """Compare the applied physical error weights of every actual timed integration."""
    if document["engine"]["name"] != "opencor":
        return None
    simulation = document["simulation"]
    reports = simulation.get("absolute_tolerances")
    if document["corpus"]["name"] in {"petab-testsuite", "petab-benchmark"}:
        # Legacy PEtab proofs used the ordinary SBMLModel's per-state vector.
        # The PEtab solver applies its scalar directly to the native state.
        absolute = (simulation.get("tolerances") or {}).get("absolute")
        if absolute is None:
            return None
        for entry in (reports or {}).get("timed", []):
            weights = entry["weights"]
            if weights.get("initial_sample"):
                continue
            if (
                weights.get("core_reference") != m.PETAB_CORE_WEIGHT_REFERENCE
                or weights.get("core_scalar") != absolute
            ):
                return None
            if weights.get("equivalent") is True and not (
                weights.get("states")
                and all(
                    state.get("core_target")
                    == absolute
                    == state.get("applied_in_core_coordinate")
                    for state in weights["states"]
                )
            ):
                return None
    return m.timed_weights_equivalent(reports)


def _row(document: Mapping[str, Any]) -> dict[str, Any]:
    """Get the summary of a measurement by the names of `SUMMARY_COLUMNS` and its phases."""
    status = document["status"]
    row: dict[str, Any] = {
        "engine": document["engine"]["name"],
        "path": m.row_path(document),
        "code": status["code"],
        "result": result_of(document),
        "message": message_of(document),
        "opencor_timed_equivalent": _opencor_timed_equivalent(document),
        "integrator_backend": document["engine"].get("integrator_backend"),
        "model_backend": document["engine"].get("model_backend"),
    }
    for name in AGREEMENTS:
        agreement = document["agreement"].get(name)
        if agreement:
            row[f"{name}_rel"] = _number(agreement.get("max_rel"))
            row[f"{name}_abs"] = _number(agreement.get("max_abs"))
            row[f"{name}_worst"] = agreement.get("worst")
            row[f"{name}_passed"] = bool(agreement["passed"])
    for phase, timing in document["timings"].items():
        row[f"t:{phase}"] = _number(timing["median"])
    return row


def _sbml_sources(model: Mapping[str, Any]) -> tuple[str, ...]:
    """Get the verified SBML file digests, including those named by a PEtab problem."""
    if hashes := model.get("sbml_hashes"):
        return tuple(sorted(set(hashes)))
    if model.get("sha256") and Path(model["source"]).suffix.lower() in {
        ".sbml",
        ".xml",
    }:
        return (model["sha256"],)
    return ()


def _source_clusters(entries: Iterable[_Entry]) -> dict[tuple[str, str], str]:
    """Group tasks connected by any shared SBML input, across the complete run."""
    sources: dict[tuple[str, str], set[tuple[str, ...]]] = defaultdict(set)
    for entry in entries:
        sources[entry.dataset, entry.model].add(entry.sbml_sources)
    # Conflicting measurements cannot establish the source of a task.
    verified = {
        task: next(iter(sets))
        for task, sets in sources.items()
        if len(sets) == 1 and () not in sets
    }
    neighbors: dict[str, set[str]] = defaultdict(set)
    for hashes in verified.values():
        first = hashes[0]
        for digest in hashes:
            neighbors[first].add(digest)
            neighbors[digest].add(first)
    by_digest = {}
    while neighbors:
        pending = [next(iter(neighbors))]
        component = set()
        while pending:
            digest = pending.pop()
            if digest not in component:
                component.add(digest)
                pending.extend(neighbors.pop(digest))
        if len(component) == 1:
            cluster = f"sbml:{next(iter(component))}"
        else:
            joined = "\n".join(sorted(component)).encode("ascii")
            cluster = f"sbml-set:{hashlib.sha256(joined).hexdigest()}"
        by_digest.update(dict.fromkeys(component, cluster))
    return {task: by_digest[hashes[0]] for task, hashes in verified.items()}


def _collect(inputs: Sequence[Path], *, check_versions: bool = False) -> _Found:
    """Find the measurements of the inputs; the first of a model, engine and path is kept.

    A JSON file which cannot be read or parsed, e.g. one a killed job left
    truncated, is listed in `unreadable`, so it never vanishes from a run
    without a trace; a JSON file which is no measurement (a task of the native
    benchmark) is passed over.
    """
    found = _Found()
    python_versions: dict[str, tuple[str, str | None, bool]] = {}
    for path in _files(inputs):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            found.unreadable.append(f"{path}: {type(err).__name__}: {err}"[:300])
            continue
        if not isinstance(document, dict) or document.get("schema") != m.SCHEMA_VERSION:
            continue
        dataset = dataset_of(document)
        engine = document["engine"]["name"]
        key = (dataset, str(document["model"]["id"]), engine, m.row_path(document))
        if key in found.entries:
            found.duplicates += 1
            continue
        found.entries[key] = _Entry(
            file=path,
            dataset=dataset,
            corpus=str(document["corpus"]["name"]),
            version=str(document["corpus"]["version"]),
            model=key[1],
            engine=engine,
            path=key[3],
            row=_row(document),
            sha256=document["model"].get("sha256"),
            sbml_sources=_sbml_sources(document["model"]),
            size=document["model"].get("size"),
            measured=_measured_with(document),
        )
        environment = document["environment"]
        if check_versions and document["path"] == "python":
            for package in ("sbmlsim", "sbmlsim-core"):
                version = environment["packages"].get(package)
                source = environment.get("sources", {}).get(package, {})
                identity = (version, source.get("commit"), bool(source.get("dirty")))
                if (
                    not version
                    or python_versions.setdefault(package, identity) != identity
                ):
                    raise ValueError(
                        f"Missing or inconsistent {package} version in {path}"
                    )
        for name in environment["packages"]:
            version = m.exact_version(name, environment)
            if version is not None:
                found.packages[name].add(version)
        found.engines[(engine, key[3])].add(str(document["engine"]["version"]))
        # the load of a measurement is its own, the machine is the same
        machine = {k: v for k, v in environment["machine"].items() if k != "load"}
        found.machines[json.dumps(machine, sort_keys=True)] += 1
        if environment.get("python"):
            found.pythons.add(str(environment["python"]))
        found.created.append(str(document["created"]))
        found.stack.add(document)
    return found


def _write_json(path: Path, content: Any) -> int:
    """Write compact JSON, its bytes."""
    text = json.dumps(content, separators=(",", ":"), allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n", encoding="utf-8")
    return len(text) + 1


@dataclass(frozen=True)
class _Scale:
    """The integer steps the values of an axis are stored in: `low + k * step`."""

    low: float
    step: float

    @classmethod
    def of(cls, values: Sequence[np.ndarray]) -> _Scale:
        """Get the scale of the finite values of an axis."""
        finite = [v[np.isfinite(v)] for v in values]
        finite = [v for v in finite if v.size]
        if not finite:
            return cls(0.0, 1.0)
        low = min(float(v.min()) for v in finite)
        high = max(float(v.max()) for v in finite)
        span = high - low
        reference = span if span > 0 else abs(low)
        if not reference > 0:
            return cls(0.0, 1.0)
        step = 10.0 ** math.floor(math.log10(reference * RESOLUTION))
        return cls(math.floor(low / step) * step if span > 0 else low, step)

    def integers(self, values: np.ndarray) -> list[int | None]:
        """Get values as differences of integers of steps, a value which is not finite `None`.

        The first finite value is its integer `k` of `low + k * step`, every
        later one the difference to the integer of the finite value before
        it, so the numbers of a smooth line stay short.
        """
        encoded: list[int | None] = []
        before = 0
        for v in values.tolist():
            if not math.isfinite(v):
                encoded.append(None)
                continue
            k = round((v - self.low) / self.step)
            encoded.append(k - before)
            before = k
        return encoded

    def to_dict(self) -> dict[str, float]:
        """Get the scale as the file of a model has it."""
        return {"low": self.low, "step": self.step}


def _units(values: np.ndarray, low: float, span: float) -> np.ndarray:
    """Get values in units of the span of their axis."""
    return (values - low) / span if span > 0 else np.zeros_like(values)


def _kept(
    x: np.ndarray, y: np.ndarray, frame: tuple[float, float, float, float]
) -> np.ndarray:
    """Get the points of a line of a plot which are kept, as the chart of sbmlsim-core thins it.

    A line of fewer than `THIN_MIN_POINTS` points is kept whole; otherwise the
    points of its smallest and its largest value, every value which is not
    finite with its neighbours and the points `kept_points` keeps within
    `THIN_TOLERANCE` of the span of the axes of the plot.
    """
    thinning = _thinning()
    if x.size < int(thinning.THIN_MIN_POINTS):
        return np.ones(x.shape, dtype=bool)
    x_low, x_span, y_low, y_span = frame
    keep = np.zeros(x.shape, dtype=bool)
    finite = np.isfinite(y)
    if finite.any():
        keep[np.argmin(np.where(finite, y, np.inf))] = True
        keep[np.argmax(np.where(finite, y, -np.inf))] = True
    return np.asarray(
        thinning.kept_points(
            _units(x, x_low, x_span),
            _units(y, y_low, y_span),
            float(thinning.THIN_TOLERANCE),
            keep=keep,
        ),
        dtype=bool,
    )


def _frame(values: Sequence[np.ndarray]) -> tuple[float, float]:
    """Get the low end and the span of the finite values of an axis."""
    finite = [v[np.isfinite(v)] for v in values]
    finite = [v for v in finite if v.size]
    if not finite:
        return 0.0, 0.0
    low = min(float(v.min()) for v in finite)
    return low, max(float(v.max()) for v in finite) - low


def timecourses_of(documents: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    """Get the time courses of the measurements of a model, every engine and path.

    Args:
        documents: the measurements of the model, in the order of the engines
            and paths.

    Returns:
        The output shown (`FIGURE_OUTPUTS`), the columns plotted and how many
        the model has, the units the model states for the time and the
        columns (of the first output which carries them), the scale of the
        time and of every column, and per engine and path its points per
        column (`[x, y]`, integers of the scales, each the difference to the
        integer before it, `None` for a column it lacks); `None` when no
        measurement has an output.
    """
    from sbmlsim_compare.native.outputs import decode

    found: list[tuple[Mapping[str, Any], dict[str, np.ndarray]]] = []
    output = None
    units: dict[str, str] = {}
    for document in documents:
        outputs = document.get("outputs") or {}
        name = next((n for n in FIGURE_OUTPUTS if n in outputs), None)
        if name is None:
            continue
        columns, values = decode(outputs[name])
        if not columns or columns[0] != "time" or len(values) == 0:
            continue
        output = output or name
        for column, unit in (outputs[name].get("units") or {}).items():
            units.setdefault(column, unit)
        found.append((document, {c: values[:, k] for k, c in enumerate(columns)}))
    if not found:
        return None
    every: list[str] = []
    for _document, columns in found:
        every.extend(c for c in columns if c != "time" and c not in every)
    plotted = shown_columns([d for d, _c in found], every, MAX_PLOTS)
    times = [columns["time"] for _d, columns in found]
    time_scale = _Scale.of(times)
    x_low, x_span = _frame(times)
    scales = []
    lines: list[dict[str, Any]] = [
        {"engine": d["engine"]["name"], "path": m.row_path(d), "points": []}
        for d, _c in found
    ]
    for column in plotted:
        values = [c[column] for _d, c in found if column in c]
        scale = _Scale.of(values)
        scales.append(scale.to_dict())
        y_low, y_span = _frame(values)
        for line, (_document, columns) in zip(lines, found, strict=True):
            if column not in columns:
                line["points"].append(None)
                continue
            x, y = columns["time"], columns[column]
            kept = _kept(x, y, (x_low, x_span, y_low, y_span))
            line["points"].append(
                [time_scale.integers(x[kept]), scale.integers(y[kept])]
            )
    return {
        "output": output,
        "columns": plotted,
        "total": len(every),
        "units": {c: units[c] for c in ("time", *plotted) if c in units},
        "time": time_scale.to_dict(),
        "scales": scales,
        "lines": lines,
    }


def _measurement_detail(document: Mapping[str, Any]) -> dict[str, Any]:
    """Get a measurement as the file of its model has it, without its outputs."""
    detail = {
        "engine": document["engine"],
        "path": m.row_path(document),
        "created": document["created"],
        "status": document["status"],
        "result": result_of(document),
        "timings": document["timings"],
        "agreement": document["agreement"],
    }
    if "absolute_tolerances" in document["simulation"]:
        detail["absolute_tolerances"] = document["simulation"]["absolute_tolerances"]
    if document.get("values"):
        detail["values"] = document["values"]
    return detail


def _model_file(dataset: str, entries: Sequence[_Entry], out: Path) -> tuple[int, bool]:
    """Write the file of a model; its bytes and whether it has time courses."""
    documents = [json.loads(e.file.read_text(encoding="utf-8")) for e in entries]
    first = documents[0]
    simulation = {
        k: v
        for k, v in first["simulation"].items()
        if k in ("kind", "start", "end", "steps", "points", "tolerances", "reference")
    }
    timecourses = timecourses_of(documents)
    content = {
        "contract": MODEL_CONTRACT,
        "dataset": dataset,
        "corpus": first["corpus"],
        "model": first["model"],
        "simulation": simulation,
        "measurements": [_measurement_detail(d) for d in documents],
        "timecourses": timecourses,
    }
    size = _write_json(out / f"{model_key(entries[0].model)}.json", content)
    return size, timecourses is not None


def model_sizes(entries: Iterable[_Entry]) -> dict[tuple[str, str], dict[str, int]]:
    """Get the size of every model of the measurements, by its dataset and id.

    The size a measurement of the model in its dataset records, else the one
    a measurement of the same file (by its sha256) records in another dataset
    of the run, so a path which records no size, e.g. a native path, gets the
    size of the Python path of its model and the native benchmark of BioModels
    the one of the corpus run. A model which no measurement gives a size of
    has none.
    """
    entries = list(entries)
    by_file: dict[str, dict[str, int]] = {}
    sizes: dict[tuple[str, str], dict[str, int]] = {}
    for entry in entries:
        if entry.size is None:
            continue
        sizes.setdefault((entry.dataset, entry.model), entry.size)
        if entry.sha256:
            by_file.setdefault(entry.sha256, entry.size)
    for entry in entries:
        key = (entry.dataset, entry.model)
        if key not in sizes and entry.sha256 in by_file:
            sizes[key] = by_file[entry.sha256]
    return sizes


def _kind_of(dataset: str) -> str:
    """Get the kind of a dataset, `native` for the native benchmark, else `corpus`."""
    return "native" if dataset.startswith("native-") else "corpus"


def _summary(
    dataset: str,
    entries: Sequence[_Entry],
    timecourses: Mapping[str, bool],
    sizes: Mapping[tuple[str, str], dict[str, int]] | None = None,
    timing: Mapping[str, Any] | None = None,
    *,
    clusters: Mapping[tuple[str, str], str],
) -> dict[str, Any]:
    """Get the summary of a dataset, with its phases (`timing_phases`) when given."""
    sizes = sizes or {}
    phases = _ordered_phases(
        p.removeprefix("t:") for e in entries for p in e.row if p.startswith("t:")
    )
    columns = [
        *SUMMARY_COLUMNS,
        *(f"t:{p}" for p in phases),
        *(f"p:{p}" for p in tp.PHASES),
    ]
    models = sorted({e.model for e in entries})
    index = {model: k for k, model in enumerate(models)}
    first = entries[0]
    kind = _kind_of(dataset)
    if timing is None:
        timing = timing_phases(dataset, first.corpus, kind, entries, sizes)
    rows = []
    for entry in sorted(
        entries, key=lambda e: (index[e.model], *_sort_key(e.engine, e.path))
    ):
        values = {
            **entry.row,
            **timing["times"][(entry.model, entry.engine, entry.path)],
            "model": index[entry.model],
        }
        rows.append([values.get(c) for c in columns])
    content: dict[str, Any] = {
        "contract": SUMMARY_CONTRACT,
        "dataset": dataset,
        "corpus": first.corpus,
        "kind": kind,
        "version": first.version,
        "columns": columns,
        "phases": timing["phases"],
        "models": [
            {
                "id": model,
                "key": model_key(model),
                "cluster": clusters.get((dataset, model)),
                "timecourses": timecourses.get(model, False),
                "size": sizes.get((dataset, model)),
            }
            for model in models
        ],
        "rows": rows,
    }
    measured = _measured_block(entries)
    if measured:
        content["measured"] = measured
    if dataset in DATASET_NOTES:
        content["note"] = DATASET_NOTES[dataset]
    elif benchmark.is_sweep(dataset):
        content["note"] = SWEEP_NOTE.format(points=dataset[len("sweep-") :])
    return content


#: what a measurement records of the run of one model, which `_measured_block`
#: publishes so a reader of the dashboard sees what a time was measured with:
#: the output times of its simulation, the points of its scan, the timed
#: simulations of a round, the untimed ones before them and the rounds the
#: median is over, see `benchmark.ModelConfiguration`
MEASURED_VALUES: Final[tuple[str, ...]] = (
    "output_times",
    "points",
    "repetitions",
    "warmups",
    "rounds",
)


def _measured_with(document: Mapping[str, Any]) -> dict[str, Any] | None:
    """Get what one measurement was made with: its tolerances and `MEASURED_VALUES`.

    The two tolerances are read together: a measurement written before
    `agreement_tolerances` records the agreement run under `tolerances`, and
    publishing that as the tolerances of the timed run would name the wrong
    numbers, so such a measurement publishes its rounds and no tolerances.
    """
    simulation = document.get("simulation") or {}
    values = document.get("values") or {}
    found: dict[str, Any] = {}
    names = ("tolerances", "agreement_tolerances")
    if all(isinstance(simulation.get(name), Mapping) for name in names):
        for name in names:
            found[name] = dict(simulation[name])
    model = {
        name: int(values[name])
        for name in MEASURED_VALUES
        if isinstance(values.get(name), (int, float))
    }
    if model:
        found["model"] = model
    return found or None


def _measured_block(entries: Sequence[_Entry]) -> dict[str, Any] | None:
    """Get what the models of a dataset were measured with, `None` when none records it.

    The tolerances are the ones of the dataset and are left out when its
    measurements disagree on them, which no run of one benchmark does; the
    other values belong to the model, since a large model is measured in
    fewer and shorter rounds than a small one.
    """
    tolerances: dict[str, list[Any]] = {}
    models: dict[str, dict[str, int]] = {}
    for entry in entries:
        found = entry.measured
        if not found:
            continue
        for name in ("tolerances", "agreement_tolerances"):
            if name in found and found[name] not in tolerances.setdefault(name, []):
                tolerances[name].append(found[name])
        if "model" in found:
            models.setdefault(entry.model, found["model"])
    block: dict[str, Any] = {
        name: values[0] for name, values in tolerances.items() if len(values) == 1
    }
    if models:
        block["models"] = {model: models[model] for model in sorted(models)}
    return block or None


def timing_phases(
    dataset: str,
    corpus: str,
    kind: str,
    entries: Sequence[_Entry],
    sizes: Mapping[tuple[str, str], dict[str, int]],
) -> dict[str, Any]:
    """Get the phases of the comparison of a dataset (`sbmlsim_compare.timings`).

    Args:
        dataset: the dataset.
        corpus: its corpus.
        kind: its kind, `corpus` or `native`.
        entries: its measurements.
        sizes: the size of every model by its dataset and id (`model_sizes`).

    Returns:
        `times`, the time of every phase of a measurement as `p:<phase>` by
        its model, engine and path, and `phases`: `table` (`warm` or `cold`),
        `order` (the phases), `labels`, `reference` (the engine and path the
        relative times are taken against), `definitions` (every phase of every
        engine and path, `timings.phase_definitions`), `relative` (the models,
        geometric mean and median of the times relative to the reference, by
        phase and series, the reference itself left out) and `trends` (the
        least squares line of the time over the size of the models in log-log
        space, by phase and series, `timings.trend`).
    """
    table = tp.table_of(corpus, kind)
    times: dict[tuple[str, str, str], dict[str, float | None]] = {}
    measured: dict[tuple[str, str], list[dict[str, float | None]]] = defaultdict(list)
    ordered = sorted(entries, key=lambda e: _sort_key(e.engine, e.path))
    for entry in ordered:
        raw = {
            k.removeprefix("t:"): v for k, v in entry.row.items() if k.startswith("t:")
        }
        measured[(entry.engine, entry.path)].append(raw)
        phases = tp.phase_times(raw, tp.entry_of(table, entry.engine, entry.path))
        times[(entry.model, entry.engine, entry.path)] = {
            f"p:{p}": v for p, v in phases.items()
        }
    definitions = tp.phase_definitions(table, measured)
    series = list(definitions)
    by_series: dict[str, dict[str, dict[str, float | None]]] = {
        s: {p: {} for p in tp.PHASES} for s in series
    }
    for (model, engine, path), phases in times.items():
        for p in tp.PHASES:
            by_series[f"{engine}/{path}"][p][model] = phases[f"p:{p}"]
    relative, trends = _phase_statistics(
        by_series, lambda model: _size_count(sizes.get((dataset, model)))
    )
    return {
        "times": times,
        "phases": {
            "table": table,
            "order": list(tp.PHASES),
            "labels": dict(tp.PHASE_LABELS),
            "reference": tp.REFERENCE,
            "definitions": definitions,
            "relative": relative,
            "trends": trends,
        },
    }


def _size_count(size: Mapping[str, int] | None) -> int:
    """Get the size of a model the timings are drawn over: its species and parameters."""
    return (size or {}).get("species", 0) + (size or {}).get("parameters", 0)


def _phase_statistics(
    by_series: Mapping[str, Mapping[str, Mapping[str, float | None]]],
    size_of: Callable[[str], int],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Get the relative times and the trends of every phase and series.

    Args:
        by_series: the time of every phase of every model (or task) by series
            and phase.
        size_of: the size of a model (or task), 0 without one.

    Returns:
        The relative statistics against `timings.REFERENCE` on the same
        models, by phase and series without the reference, and the trend of
        every phase and series of a size, `timings.trend`.
    """
    relative: dict[str, dict[str, Any]] = {}
    trends: dict[str, dict[str, Any]] = {}
    for p in tp.PHASES:
        reference = by_series.get(tp.REFERENCE, {}).get(p, {})
        relative[p] = {
            s: tp.relative_stats(tp.relative_times(times[p], reference).values())
            for s, times in by_series.items()
            if s != tp.REFERENCE and reference
        }
        trends[p] = {}
        for s, times in by_series.items():
            points = []
            for key, value in times[p].items():
                count = size_of(key)
                if value is not None and count > 0:
                    points.append((float(count), value))
            fit = tp.trend(points)
            if fit is not None:
                trends[p][s] = fit
    return relative, trends


def task_key(dataset: str, model: str) -> str:
    """Get the key of a model in its dataset, a task: `<dataset>:<model>`."""
    return f"{dataset}:{model}"


def pooled_datasets(timings: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """Get the datasets the comparison of all corpora of a run pools.

    The runs of the corpora, which time one cold load and one simulation
    each; a native benchmark and the benchmark of the engines time warm
    rounds in another harness and stay apart.

    Args:
        timings: the phases of every dataset (`timing_phases`) by its id.

    Returns:
        The ids of the datasets, sorted.
    """
    return sorted(
        d
        for d, timing in timings.items()
        if _kind_of(d) == "corpus" and timing["phases"]["table"] == "cold"
    )


def pooled_phases(
    timings: Mapping[str, Mapping[str, Any]],
    sizes: Mapping[tuple[str, str], dict[str, int]],
) -> dict[str, Any] | None:
    """Get the comparison of the phases over all corpora of a run together.

    A model is a task of its corpus: a model of several corpora counts once
    per corpus, and its time is relative to the reference on the same task,
    so a ratio never mixes two corpora; the trends are fitted to the points
    of every corpus.

    Args:
        timings: the phases of every dataset (`timing_phases`) by its id.
        sizes: the size of every model by its dataset and id (`model_sizes`).

    Returns:
        `datasets` (the corpora pooled, `pooled_datasets`), `reference`,
        `relative` and `trends` as in the `phases` of a summary, and `counts`:
        by phase, series and corpus the models with a time (`models`) and
        with a time relative to the reference (`relative`); `None` for fewer
        than two corpora.
    """
    datasets = pooled_datasets(timings)
    if len(datasets) < 2:
        return None
    by_series: dict[str, dict[str, dict[str, float | None]]] = {}
    for dataset in datasets:
        for (model, engine, path), phases in timings[dataset]["times"].items():
            series = by_series.setdefault(
                f"{engine}/{path}", {p: {} for p in tp.PHASES}
            )
            for p in tp.PHASES:
                series[p][task_key(dataset, model)] = phases[f"p:{p}"]
    by_series = {
        s: by_series[s]
        for s in sorted(by_series, key=lambda s: _sort_key(*s.split("/")))
    }

    def size_of(task: str) -> int:
        dataset, _, model = task.partition(":")
        return _size_count(sizes.get((dataset, model)))

    relative, trends = _phase_statistics(by_series, size_of)
    counts: dict[str, dict[str, dict[str, dict[str, int]]]] = {}
    for p in tp.PHASES:
        reference = by_series.get(tp.REFERENCE, {}).get(p, {})
        counts[p] = {}
        for s, times in by_series.items():
            ratios = tp.relative_times(times[p], reference) if s != tp.REFERENCE else {}
            per: dict[str, dict[str, int]] = {}
            for task, value in times[p].items():
                if value is None or not value > 0:
                    continue
                count = per.setdefault(
                    task.partition(":")[0], {"models": 0, "relative": 0}
                )
                count["models"] += 1
                count["relative"] += task in ratios
            counts[p][s] = per
    return {
        "datasets": datasets,
        "reference": tp.REFERENCE,
        "relative": relative,
        "trends": trends,
        "counts": counts,
    }


def _counts(entries: Iterable[_Entry]) -> dict[str, list[int]]:
    """Get the models which pass and the models per engine and path, `engine/path` keyed."""
    counts: dict[str, list[int]] = {}
    for entry in sorted(entries, key=lambda e: _sort_key(e.engine, e.path)):
        count = counts.setdefault(f"{entry.engine}/{entry.path}", [0, 0])
        count[0] += entry.row["result"] == "pass"
        count[1] += 1
    return counts


def run_id_of(run: str, created: datetime.datetime) -> str:
    """Get the id of a published run: its UTC date and the id of its workflow run."""
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in run).strip("-")
    if not safe:
        raise ValueError(f"The run id '{run}' has no letter or digit.")
    return f"{created.astimezone(datetime.UTC):%Y-%m-%d}-{safe}"


def read_index(root: Path) -> dict[str, Any]:
    """Read the index of the published results, an empty one where there is none."""
    path = Path(root) / INDEX_FILE
    if not path.is_file():
        return {"contract": INDEX_CONTRACT, "runs": []}
    index = json.loads(path.read_text(encoding="utf-8"))
    if index.get("contract") != INDEX_CONTRACT:
        raise ValueError(f"{path} is no {INDEX_CONTRACT} but {index.get('contract')}.")
    return index


@dataclass(frozen=True)
class Published:
    """A run written into the published results.

    Attributes:
        directory: the directory of the run.
        run: its `run.json`.
    """

    directory: Path
    run: dict[str, Any]


def _require_coverage(base: Path, found: _Found) -> None:
    """Check all published model, engine and path keys against the raw inputs."""
    manifest = json.loads((base / "run.json").read_text(encoding="utf-8"))
    if not manifest["datasets"] or found.unreadable:
        raise ValueError("Coverage requires a populated base run and readable inputs.")
    for dataset in manifest["datasets"]:
        name = dataset["id"]
        summary = json.loads((base / "summary" / f"{name}.json").read_text("utf-8"))
        columns = summary["columns"]
        for values in summary["rows"]:
            row = dict(zip(columns, values, strict=True))
            model = summary["models"][row["model"]]["id"]
            key = (name, model, row["engine"], row["path"])
            if key not in found.entries:
                raise ValueError(
                    f"Missing measurement from base run {manifest['id']}: {key}"
                )


def publish(
    inputs: Sequence[Path],
    root: Path,
    run: str,
    *,
    commit: str | None = None,
    run_url: str | None = None,
    trigger: str | None = None,
    timings_note: str | None = None,
    require_coverage: Path | None = None,
    created: datetime.datetime | None = None,
    kind: str = "corpora",
    channel: str | None = None,
) -> Published:
    """Publish the measurements of a run into the published results.

    Args:
        inputs: the directories (or files) of the measurements, e.g. the
            artifacts of the jobs of a run; of the measurements of one model,
            engine and path in a dataset the first is kept, in the order of
            the inputs and of their files.
        root: the published results, the checkout of the branch `results`:
            the run goes into `runs/<UTC date>-<run>/` (replaced when it is
            there), `index.json` lists it, and the models of the runs before
            the latest `KEEP_MODELS` are removed (`models` of their entry
            false).
        run: the id of the workflow run, e.g. `GITHUB_RUN_ID`.
        commit: the commit of sbmlsim-compare the run measured with.
        run_url: the page of the workflow run.
        trigger: what started the run, e.g. `schedule` or `workflow_dispatch`.
        timings_note: what the run says of its timings beside the note of
            its runners (`timings_note_of`), e.g. that its machine was loaded.
        require_coverage: the published run whose measurement keys must all exist.
        created: the time of the publication, now without.
        kind: the kind of the run (`RUN_KINDS`): a run of the corpora, or of
            the speed benchmarks on the benchmark machine, which the dashboard
            lists but does not show first.
        channel: the engines of a run of the benchmark (`CHANNELS`), their
            releases without; a run of the corpora has none.

    Returns:
        The directory of the run and its `run.json`.

    Raises:
        ValueError: when the inputs hold no measurement.
    """
    if kind not in RUN_KINDS:
        raise ValueError(f"Unknown kind of a run '{kind}', the kinds are {RUN_KINDS}.")
    if channel is not None and channel not in CHANNELS:
        raise ValueError(f"Unknown engines '{channel}', they are {CHANNELS}.")
    if channel is not None and kind != "benchmark":
        raise ValueError("Only a run of the benchmark has the engines of a channel.")
    if kind == "benchmark" and channel is None:
        channel = "release"
    labels = {"channel": channel} if channel is not None else {}
    created = created or datetime.datetime.now(datetime.UTC)
    found = _collect(inputs, check_versions=require_coverage is not None)
    if not found.entries:
        raise ValueError(f"No measurement in {', '.join(str(p) for p in inputs)}.")
    if require_coverage is not None:
        _require_coverage(require_coverage, found)
    run_id = run_id_of(run, created)
    directory = Path(root) / RUNS_DIR / run_id
    if directory.exists():
        shutil.rmtree(directory)
    by_dataset: dict[str, list[_Entry]] = defaultdict(list)
    for entry in found.entries.values():
        by_dataset[entry.dataset].append(entry)
    sizes: dict[str, dict[str, int]] = {}
    model_size = model_sizes(found.entries.values())
    clusters = _source_clusters(found.entries.values())
    timings: dict[str, dict[str, Any]] = {}
    datasets = []
    for dataset in sorted(by_dataset):
        entries = by_dataset[dataset]
        by_model: dict[str, list[_Entry]] = defaultdict(list)
        for entry in entries:
            by_model[entry.model].append(entry)
        with_timecourses: dict[str, bool] = {}
        model_bytes = 0
        for model, group in sorted(by_model.items()):
            group.sort(key=lambda e: _sort_key(e.engine, e.path))
            size, with_timecourses[model] = _model_file(
                dataset, group, directory / "models" / dataset
            )
            model_bytes += size
        timings[dataset] = timing_phases(
            dataset, entries[0].corpus, _kind_of(dataset), entries, model_size
        )
        summary = _summary(
            dataset,
            entries,
            with_timecourses,
            model_size,
            timings[dataset],
            clusters=clusters,
        )
        summary_bytes = _write_json(directory / "summary" / f"{dataset}.json", summary)
        sizes[dataset] = {"summary": summary_bytes, "models": model_bytes}
        datasets.append(
            {
                "id": dataset,
                "corpus": summary["corpus"],
                "kind": summary["kind"],
                "version": summary["version"],
                "models": len(by_model),
                "measurements": len(entries),
                "timecourses": sum(with_timecourses.values()),
                "sized": sum((dataset, model) in model_size for model in by_model),
                "counts": _counts(entries),
                "bytes": summary_bytes + model_bytes,
            }
        )
    total = sum(s["summary"] + s["models"] for s in sizes.values())
    machines = [
        {**json.loads(machine), "measurements": count}
        for machine, count in found.machines.most_common()
    ]
    content: dict[str, Any] = {
        "contract": RUN_CONTRACT,
        "id": run_id,
        "kind": kind,
        **labels,
        "created": created.astimezone(datetime.UTC).isoformat(timespec="seconds"),
        "measured": {"first": min(found.created), "last": max(found.created)},
        "commit": commit,
        "run_url": run_url,
        "trigger": trigger,
        "engines": [
            {"engine": engine, "path": path, "versions": sorted(versions)}
            for (engine, path), versions in sorted(
                found.engines.items(), key=lambda item: _sort_key(*item[0])
            )
        ],
        "packages": {name: sorted(v) for name, v in sorted(found.packages.items())},
        "python": sorted(found.pythons),
        "machines": machines,
        # the stack of the run, the rows of the table of the page of the benchmark
        "stack": stack_.published(found.stack.stack()),
        "datasets": datasets,
        "duplicates": found.duplicates,
        "unreadable": found.unreadable,
        "thinning": {
            "tolerance": float(_thinning().THIN_TOLERANCE),
            "resolution": RESOLUTION,
        },
        "notes": {"timings": timings_note_of(machines), "run": timings_note},
        "bytes": total,
    }
    pooled = pooled_phases(timings, model_size)
    if pooled is not None:
        content["pooled"] = pooled
    _write_json(directory / "run.json", content)
    index = read_index(root)
    runs = [r for r in index["runs"] if r.get("id") != run_id]
    runs.append(
        {
            "id": run_id,
            "kind": kind,
            **labels,
            "created": content["created"],
            "commit": commit,
            "run_url": run_url,
            "trigger": trigger,
            "bytes": total,
            "models": True,
            "counts": {d["id"]: d["counts"] for d in datasets},
        }
    )
    runs.sort(key=lambda r: (r["created"], r["id"]))
    for kept, entry in enumerate(reversed(runs)):
        if kept >= KEEP_MODELS and entry.get("models", True):
            shutil.rmtree(
                Path(root) / RUNS_DIR / entry["id"] / "models", ignore_errors=True
            )
            entry["models"] = False
    _write_json(Path(root) / INDEX_FILE, {"contract": INDEX_CONTRACT, "runs": runs})
    return Published(directory, content)


def _thinning() -> Any:
    """Get the thinning of the charts of sbmlsim-core, `sbmlsim_core.chart.thinning`."""
    import importlib

    from sbmlsim.engine import import_core

    import_core()
    return importlib.import_module("sbmlsim_core.chart.thinning")


def size_text(size: int) -> str:
    """Get a size in bytes as a text, e.g. `3.2 MB`."""
    for unit, scale in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if size >= scale:
            return f"{size / scale:.1f} {unit}"
    return f"{size} B"
