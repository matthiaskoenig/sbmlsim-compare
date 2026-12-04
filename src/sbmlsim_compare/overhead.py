"""The cost of the Python bindings of every engine: its native path against its Python path.

The native benchmark (`docs/native.md`) measures one simulation of a model on
the Python path of an engine and on its native path, the same work by
construction and by proof: the Rust path of sbmlsim-core runs the request
sbmlsim sends to the bindings, the C++ path of roadrunner executes the
segment plan of its Python path, and the C++ path of AMICI replays every call
its Python path made into AMICI, and each agrees with its Python path bit for
bit (`agreement.python` of the native measurement, which the equivalence
check writes). A pair whose native path did not run the build of the Python
path, or whose outputs were not proven equal, measured other work and is
left out (`Pair.proven`).

For every model and engine a phase is compared on the two paths (`PHASES`):

- `load`: a compiled model made ready to simulate; on the Python path
  `load_model` of the engine, which finds the model compiled, on the native
  path the instantiation of the compiled module in the runtime (sbmlsim-core,
  `instantiate`), the load of roadrunner, which finds the model in the cache
  of its JIT, and the creation of the generated model of AMICI;
- `simulate`: the timed simulation of the task.

The overhead of the bindings is `python / native` (how many times the
native time the Python path takes) and `python - native` (what it adds, in
milliseconds); the ratios are averaged over the models with the geometric
mean (`benchmark.geometric_mean`), the mean of ratios, and the differences
with the median, since the models differ in size by orders of magnitude.
Next to it every path of every engine is put relative to sbmlsim-core native
(Rust) on the same model and phase, which is exactly 1 (`relative_to_core`).

`write_page` writes the tables between the markers `START` and `END` of the
page of the benchmark, and `figures` draws them with the renderer of
sbmlsim-core in the palette of the site: the native path of an engine is a
hollow dot of its colour, its Python path a filled dot of the same colour, so
an engine is one colour and a path one shape on every figure.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare.benchmark import geometric_mean
from sbmlsim_compare.palette import engine_colour

#: the native path of every engine which has one
NATIVE_PATHS: Final[dict[str, str]] = {
    "core": "rust",
    "roadrunner": "cpp",
    "amici": "cpp",
    "opencor": "cpp",
}

#: the name of a native path in a table and a figure
PATH_LABELS: Final[dict[str, str]] = {"rust": "Rust", "cpp": "C++", "python": "Python"}

#: the name of an engine in a table and a figure
ENGINE_LABELS: Final[dict[str, str]] = {"core": "sbmlsim-core"}

#: the corpus of the native benchmark the page reports, the models of the
#: engine benchmark
CORPUS: Final = "benchmark"


@dataclass(frozen=True)
class Phase:
    """A phase compared on the two paths of an engine.

    Attributes:
        name: the name of the phase in the tables.
        python: the phase of the measurement of the Python path.
        native: the phase of the measurement of the native path.
    """

    name: str
    python: str
    native: str


#: the phases of every engine, see the module
PHASES: Final[dict[str, tuple[Phase, ...]]] = {
    "core": (
        Phase("load", "load", "instantiate"),
        Phase("simulate", "simulate", "simulate"),
    ),
    "roadrunner": (
        Phase("load", "load", "load"),
        Phase("simulate", "simulate", "simulate"),
    ),
    "amici": (Phase("load", "load", "load"), Phase("simulate", "simulate", "simulate")),
    # the C++ path reads the CellML the Python path converted, so the load of
    # both is the load of the CellML in libOpenCOR, without the conversion
    "opencor": (
        Phase("load", "instantiate", "instantiate"),
        Phase("simulate", "simulate", "simulate"),
    ),
}

#: the names of the phases in the order of the tables
PHASE_NAMES: Final = ("load", "simulate")

#: the marker of the start of the tables in the page of the benchmark
START: Final = "<!-- the native paths and the Python bindings, written by `report --native-page` -->"

#: the marker of their end
END: Final = "<!-- the end of the native paths -->"


def engine_label(engine: str) -> str:
    """Get the name of an engine in the tables and the figures."""
    return ENGINE_LABELS.get(engine, engine)


@dataclass(frozen=True)
class Pair:
    """The two paths of one engine on one model.

    Attributes:
        model: the id of the model.
        engine: the engine.
        native_path: the native path, `rust` or `cpp`.
        python: the medians of the phases of the Python path, in seconds.
        native: the medians of the phases of the native path, in seconds.
        proven: whether the native path agreed with the Python path by the
            native rule, the same build bit for bit: only then do the two
            paths measure the same work.
    """

    model: str
    engine: str
    native_path: str
    python: dict[str, float]
    native: dict[str, float]
    proven: bool

    def times(self, phase: str) -> tuple[float, float] | None:
        """Get the native and the Python time of a phase, `None` when a path lacks it."""
        compared = next(p for p in PHASES[self.engine] if p.name == phase)
        native = self.native.get(compared.native)
        python = self.python.get(compared.python)
        if native is None or python is None or native <= 0:
            return None
        return native, python

    def ratio(self, phase: str) -> float | None:
        """Get the overhead of the bindings, `python / native`, of a phase."""
        times = self.times(phase)
        return None if times is None else times[1] / times[0]

    def difference(self, phase: str) -> float | None:
        """Get what the bindings add to a phase, `python - native`, in seconds."""
        times = self.times(phase)
        return None if times is None else times[1] - times[0]


def _medians(document: Mapping[str, Any]) -> dict[str, float]:
    """Get the medians of the phases of a measurement of the status `ok`."""
    if document["status"]["code"] != "ok":
        return {}
    return {
        phase: float(timing["median"])
        for phase, timing in document.get("timings", {}).items()
        if timing.get("median") is not None
    }


def _proven(document: Mapping[str, Any]) -> bool:
    """Get whether a native measurement agreed with its Python path by the native rule."""
    agreement = (document.get("agreement") or {}).get("python") or {}
    criterion = (agreement.get("criterion") or {}).get("kind")
    return bool(agreement.get("passed")) and criterion == "native"


def pairs(documents: Iterable[Mapping[str, Any]], corpus: str = CORPUS) -> list[Pair]:
    """Get the two paths of every engine on every model of a corpus of the native benchmark.

    Args:
        documents: measurements; the ones of the native benchmark (with a
            `task`) of the corpus are read.
        corpus: the corpus.

    Returns:
        A pair per model and engine with both paths, in the order of the
        models as found and of `NATIVE_PATHS`.
    """
    found: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    models: dict[str, None] = {}
    for document in documents:
        if "task" not in document or document["corpus"]["name"] != corpus:
            continue
        model = str(document["model"]["id"])
        models.setdefault(model)
        found[model, document["engine"]["name"], document["path"]] = document
    result = []
    for model in models:
        for engine, path in NATIVE_PATHS.items():
            python = found.get((model, engine, "python"))
            native = found.get((model, engine, path))
            if python is None or native is None:
                continue
            result.append(
                Pair(
                    model=model,
                    engine=engine,
                    native_path=path,
                    python=_medians(python),
                    native=_medians(native),
                    proven=_proven(native),
                )
            )
    return result


@dataclass(frozen=True)
class Mean:
    """A mean over the models.

    Attributes:
        ratio: the geometric mean of the overhead `python / native`.
        difference: the median of `python - native`, in seconds.
        models: the models of the mean.
    """

    ratio: float
    difference: float
    models: int


def means(found: Sequence[Pair]) -> dict[tuple[str, str], Mean]:
    """Get the mean overhead of the bindings of every engine and phase over the models.

    Only proven pairs enter a mean, see `Pair.proven`.

    Returns:
        The means by engine and phase.
    """
    result = {}
    for engine in NATIVE_PATHS:
        for phase in PHASE_NAMES:
            proven = [p for p in found if p.engine == engine and p.proven]
            ratios = [r for p in proven if (r := p.ratio(phase)) is not None]
            differences = [d for p in proven if (d := p.difference(phase)) is not None]
            if ratios:
                result[engine, phase] = Mean(
                    ratio=geometric_mean(ratios),
                    difference=statistics.median(differences),
                    models=len(ratios),
                )
    return result


def relative_to_core(
    found: Sequence[Pair], phase: str
) -> dict[tuple[str, str, str], float]:
    """Get the time of every path of every engine relative to sbmlsim-core native (Rust).

    Args:
        found: the pairs.
        phase: the phase, compared as `PHASES` names it for every engine.

    Returns:
        The ratio by model, engine and path (`python` or the native path),
        sbmlsim-core native exactly 1; a model without a proven native time of
        sbmlsim-core has none.
    """
    reference: dict[str, float] = {}
    for pair in found:
        times = pair.times(phase)
        if pair.engine == "core" and pair.proven and times is not None:
            reference[pair.model] = times[0]
    result = {}
    for pair in found:
        times = pair.times(phase)
        base = reference.get(pair.model)
        if times is None or base is None or not pair.proven:
            continue
        result[pair.model, pair.engine, pair.native_path] = times[0] / base
        result[pair.model, pair.engine, "python"] = times[1] / base
    return result


def relative_means(found: Sequence[Pair], phase: str) -> dict[tuple[str, str], Mean]:
    """Get the geometric mean over the models of every path relative to sbmlsim-core native.

    Returns:
        The means by engine and path; `difference` is 0, a ratio to another
        engine has no difference of its own.
    """
    ratios = relative_to_core(found, phase)
    by_path: dict[tuple[str, str], list[float]] = {}
    for (_, engine, path), ratio in ratios.items():
        by_path.setdefault((engine, path), []).append(ratio)
    return {
        key: Mean(ratio=geometric_mean(values), difference=0.0, models=len(values))
        for key, values in by_path.items()
    }


def _ms(seconds: float | None) -> str:
    """Get seconds as milliseconds in a table, empty without."""
    return "" if seconds is None else f"{seconds * 1e3:.3g}"


def _ratio(value: float | None) -> str:
    """Get a ratio in a table, empty without."""
    return "" if value is None else f"{value:.3g}"


def markdown(found: Sequence[Pair]) -> str:
    """Get the tables of the native paths and the Python bindings, see the module."""
    lines = [
        "### The overhead of the Python bindings",
        "",
        "| model | engine | native | load native ms | load Python ms | load Python ÷ native | load Python − native ms | simulate native ms | simulate Python ms | simulate Python ÷ native | simulate Python − native ms |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for pair in found:
        cells = [pair.model, engine_label(pair.engine), PATH_LABELS[pair.native_path]]
        for phase in PHASE_NAMES:
            times = pair.times(phase)
            native, python = times if times is not None else (None, None)
            cells += [
                _ms(native),
                _ms(python),
                _ratio(pair.ratio(phase)),
                _ms(pair.difference(phase)),
            ]
        if not pair.proven:
            cells[0] += " (not proven)"
        lines.append("| " + " | ".join(cells) + " |")
    averaged = means(found)
    for engine, path in NATIVE_PATHS.items():
        if not any((engine, phase) in averaged for phase in PHASE_NAMES):
            continue
        count = max(
            averaged[engine, p].models for p in PHASE_NAMES if (engine, p) in averaged
        )
        cells = [f"**mean of {count}**", engine_label(engine), PATH_LABELS[path]]
        for phase in PHASE_NAMES:
            mean = averaged.get((engine, phase))
            cells += [
                "",
                "",
                _ratio(None if mean is None else mean.ratio),
                _ms(None if mean is None else mean.difference),
            ]
        lines.append("| " + " | ".join(cells) + " |")
    lines += [
        "",
        "### Relative to sbmlsim-core native",
        "",
        "| model | engine | path | load | simulate |",
        "|---|---|---|---:|---:|",
    ]
    relative = {phase: relative_to_core(found, phase) for phase in PHASE_NAMES}
    keys = list(dict.fromkeys(key for phase in PHASE_NAMES for key in relative[phase]))
    for model, engine, path in keys:
        cells = [model, engine_label(engine), PATH_LABELS[path]]
        cells += [
            _ratio(relative[phase].get((model, engine, path))) for phase in PHASE_NAMES
        ]
        lines.append("| " + " | ".join(cells) + " |")
    relative_mean = {phase: relative_means(found, phase) for phase in PHASE_NAMES}
    for engine, native in NATIVE_PATHS.items():
        for path in (native, "python"):
            shown = [relative_mean[phase].get((engine, path)) for phase in PHASE_NAMES]
            if not any(shown):
                continue
            count = max(mean.models for mean in shown if mean is not None)
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"**geometric mean of {count}**",
                        engine_label(engine),
                        PATH_LABELS[path],
                        *(
                            _ratio(None if mean is None else mean.ratio)
                            for mean in shown
                        ),
                    ]
                )
                + " |"
            )
    left_out = sorted(
        {f"{p.model} ({engine_label(p.engine)})" for p in found if not p.proven}
    )
    lines += [
        "",
        "- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI. COPASI has no native path, see [Native benchmarks](native.md#copasi).",
        "- `load` is a compiled model made ready to simulate: `load_model` of the engine on the Python path, which finds the model compiled, and on the native path the instantiation of the compiled module (sbmlsim-core), the load from the cache of the JIT (roadrunner) and the creation of the generated model (AMICI). `simulate` is the timed simulation of the model, at the settings of a run.",
        "- `Python ÷ native` is the overhead of the bindings, how many times the native time the Python path takes, and `Python − native` what they add per call in milliseconds. The rows `mean` are the geometric mean of the ratios over the models, the mean of ratios, and the median of the differences.",
        "- The second table puts every path of every engine relative to sbmlsim-core native (Rust) on the same model and phase, which is exactly 1; its rows `geometric mean` are the geometric mean over the models.",
        "- A pair enters only when its native path agreed with its Python path bit for bit, the proof that both ran the same build on the same work (`agreement.python` of the native measurement, written by `native check`)"
        + (
            f"; not proven, and left out of the means: {', '.join(left_out)}."
            if left_out
            else "."
        ),
    ]
    return "\n".join(lines) + "\n"


def write_page(found: Sequence[Pair], page: Path) -> None:
    """Write the tables of the native paths into the page of the benchmark, between `START` and `END`.

    Raises:
        ValueError: for a page without the markers.
    """
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(
            f"{page} has no markers of the native paths ({START!r}, {END!r})."
        )
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    page.write_text(
        f"{head}{START}\n\n{markdown(found)}\n{END}{tail}", encoding="utf-8"
    )


#: the size of a dot of a figure
DOT_SIZE: Final = 9.0

#: the colour of the line at 1, the secondary ink of the figures
REFERENCE_COLOUR: Final = "#52514e"


def _dot(
    plot: Any, value: float, row: str, engine: str, native: bool, legend: str | None
) -> None:
    """Draw the dot of a path of an engine: hollow for the native path, filled for the Python path."""
    colour = engine_colour(engine)
    plot.curve(
        [value],
        [row],
        line="none",
        marker="circle",
        size=DOT_SIZE,
        color=colour,
        marker_fill="#ffffff" if native else colour,
        marker_edge=colour,
        marker_edge_width=2.0,
        label=legend,
        legend=("native" if native else "python") if legend else None,
    )


def _log_axis(values: Sequence[float], label: str, around_one: bool = False) -> Any:
    """Get a logarithmic axis which spans the values, and 1 when asked."""
    from sbmlsim.plot.chart import ChartAxis

    low, high = min(values), max(values)
    if around_one:
        low, high = min(low, 1.0), max(high, 1.0)
    return ChartAxis(label=label, scale="log", grid=True, min=low / 1.6, max=high * 1.6)


def _rule(plot: Any, label: str, group: str) -> None:
    """Draw the dashed line at 1 of a plot of ratios, in a group of the legend of its own."""
    plot.rule(
        1.0,
        orientation="vertical",
        width=1.25,
        line="dashed",
        label=label,
        legend=group,
        color=REFERENCE_COLOUR,
        z=-1,
    )


def figure_paths(path: Path) -> tuple[Path, Path]:
    """Get the files of the two figures: the times per model and the means, named after `path`."""
    return path, path.with_name(f"{path.stem}-means{path.suffix}")


def figures(found: Sequence[Pair], path: Path, dpi: float = 200) -> list[Path]:
    """Draw the native paths against the Python bindings.

    The first figure has a plot per model of the time of the timed simulation
    of every engine on its native path (a hollow dot) and its Python path (a
    filled dot of the same colour) on a logarithmic axis, the distance of the
    two dots being the overhead of the bindings; the second the geometric means
    over the models: the overhead `python / native` of the load and of the
    simulation, and every path relative to sbmlsim-core native, with a dashed
    line at 1.

    Returns:
        The files written.

    Raises:
        ValueError: for pairs without a proven time.
    """
    from sbmlsim.plot.chart import Chart, ChartAxis

    proven = [p for p in found if p.proven and p.times("simulate") is not None]
    if not proven:
        raise ValueError("No pair of paths was proven to measure the same simulation.")
    models = list(dict.fromkeys(p.model for p in proven))
    engines = [e for e in NATIVE_PATHS if any(p.engine == e for p in proven)]
    names = [engine_label(e) for e in engines]
    times_path, means_path = figure_paths(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    columns = min(len(models), 3)
    rows = -(-len(models) // columns)
    chart = Chart(
        width=60 + 300 * columns,
        height=70 + (110 + 34 * len(engines)) * rows,
        title="One simulation: native (hollow) and through the Python bindings (filled)",
        rows=rows,
        columns=columns,
        hspace=0.55,
        legends=[
            {"groups": ["native", "python"], "position": "bottom", "frame": False}
        ],
    )
    for k, model in enumerate(models):
        values = [
            t * 1e3
            for p in proven
            if p.model == model
            for t in p.times("simulate") or ()
        ]
        plot = chart.plot(
            k // columns,
            k % columns,
            title=model,
            x=_log_axis(values, "ms, logarithmic"),
            y=ChartAxis(
                scale="category", categories=names, reverse=True, label_visible=False
            ),
            legend=k == 0,
        )
        for pair in proven:
            if pair.model != model:
                continue
            times = pair.times("simulate")
            assert times is not None
            native, python = (t * 1e3 for t in times)
            row = engine_label(pair.engine)
            plot.curve(
                [native, python],
                [row, row],
                line="solid",
                width=1.5,
                color=engine_colour(pair.engine),
                opacity=0.6,
            )
            first = k == 0 and pair.engine == engines[0]
            # the native dot last, so it shows where the two dots meet
            _dot(
                plot,
                python,
                row,
                pair.engine,
                False,
                "Python bindings" if first else None,
            )
            _dot(
                plot,
                native,
                row,
                pair.engine,
                True,
                "native (Rust, C++)" if first else None,
            )
    chart.save(times_path, dpi=dpi)

    averaged = means(proven)
    relative = relative_means(proven, "simulate")
    chart = Chart(
        width=60 + 330 * 3,
        height=90 + 110 + 34 * len(engines),
        title=f"The geometric mean over the {len(models)} models",
        columns=3,
        legends=[
            {
                "groups": ["native", "python", "no-overhead", "core"],
                "position": "bottom",
                "frame": False,
            }
        ],
    )
    for column, phase in enumerate(PHASE_NAMES):
        ratios = [averaged[e, phase].ratio for e in engines if (e, phase) in averaged]
        plot = chart.plot(
            0,
            column,
            title=f"{phase}: Python ÷ native",
            x=_log_axis(
                ratios, "overhead of the bindings, logarithmic", around_one=True
            ),
            y=ChartAxis(
                scale="category", categories=names, reverse=True, label_visible=False
            ),
            legend=column == 0,
        )
        _rule(plot, "no overhead = 1", "no-overhead")
        for engine in engines:
            mean = averaged.get((engine, phase))
            if mean is not None:
                _dot(plot, mean.ratio, engine_label(engine), engine, False, None)
    shown = [mean.ratio for mean in relative.values()]
    plot = chart.plot(
        0,
        2,
        title="simulate: relative to sbmlsim-core native",
        x=_log_axis(shown, "relative time, logarithmic", around_one=True),
        y=ChartAxis(
            scale="category", categories=names, reverse=True, label_visible=False
        ),
        legend=True,
    )
    _rule(plot, "sbmlsim-core native (Rust) = 1", "core")
    for engine in engines:
        for path_name in (NATIVE_PATHS[engine], "python"):
            mean = relative.get((engine, path_name))
            if mean is not None:
                native = path_name != "python"
                label = None
                if engine == engines[0]:
                    label = "native (Rust, C++)" if native else "Python bindings"
                _dot(plot, mean.ratio, engine_label(engine), engine, native, label)
    chart.save(means_path, dpi=dpi)
    return [times_path, means_path]
