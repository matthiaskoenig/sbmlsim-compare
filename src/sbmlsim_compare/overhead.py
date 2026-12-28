"""The cost of the Python bindings of every engine: its native path against its Python path.

The native benchmark (`docs/native.md`) measures one simulation of a model on
the Python path of an engine and on its native path, the same work by
construction and by proof: the Rust path of sbmlsim-core runs the request
the Python path sends to the bindings, the C++ path of roadrunner executes the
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

The JIT of sbmlsim-core (`native-jit`) is measured beside its native C model
on both of its paths, the rows `python-jit` and `rust-jit`
(`measurement.row_path`). It compiles the same functions in the process, and
the equivalence check holds it to the bits and the solver counters of the C
model, so a pair of the two (`JitPair`) is the same work on two compilers of
the model: `jit_pairs` reads them and `jit_markdown` puts the JIT relative to
the C model per phase, the compilation (the C compiler against Cranelift),
the instantiation and the timed simulation. The overhead of the Python
bindings above is the one of the native C model.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare import measurement as m
from sbmlsim_compare.benchmark import (
    FIGURE_FONTS,
    FIGURE_WIDTH,
    MODELS,
    engine_axis,
    geometric_mean,
    log_axis,
    ratio_tick,
    seconds_tick,
    version_number,
    wrapped,
)
from sbmlsim_compare.palette import engine_colour, engine_name

#: the native path of every engine which has one
NATIVE_PATHS: Final[dict[str, str]] = {
    "core": "rust",
    "roadrunner": "cpp",
    "copasi": "cpp",
    "amici": "cpp",
    "opencor": "cpp",
}

#: the name of a native path in a table and a figure
PATH_LABELS: Final[dict[str, str]] = {
    "rust": "Rust",
    "cpp": "C++",
    "python": "Python",
    "python-jit": "Python (JIT)",
    "rust-jit": "Rust (JIT)",
}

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
    # COPASI compiles a model on every load, on both paths, so the load of
    # both is the import of the SBML into COPASI
    "copasi": (
        Phase("load", "load", "load"),
        Phase("simulate", "simulate", "simulate"),
    ),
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
    """Get the name of an engine in the tables and the figures, as the dashboard names it."""
    return engine_name(engine)


def figure_label(engine: str, versions: Mapping[str, str | None]) -> str:
    """Get the row of an engine in a figure: its name and the version measured.

    A figure is read away from the page which names the run and its versions,
    so every row carries the version of the engine its two dots were measured
    with (`Pair.version`), as the figures of the engine benchmark do
    (`benchmark.figure_label`).

    Args:
        engine: the engine.
        versions: the version of every engine of the figure.

    Returns:
        The name and the version, e.g. `roadrunner 2.12.0.dev790`, the name
        alone for an engine whose version the measurements do not carry.
    """
    version = versions.get(engine)
    return f"{engine_label(engine)} {version}" if version else engine_label(engine)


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
        comparable_to_core: whether the native result also passed its cross-engine
            accuracy check and any applicable timed physical-weight check.
        version: the version of the engine the two paths were measured at,
            which the figures name in the row of the engine
            (`figure_label`), `None` for a measurement without one.
    """

    model: str
    engine: str
    native_path: str
    python: dict[str, float]
    native: dict[str, float]
    proven: bool
    comparable_to_core: bool = False
    version: str | None = None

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


def _version(document: Mapping[str, Any]) -> str | None:
    """Get the version of the engine of a measurement, without the commit beside it."""
    return version_number(str(document.get("engine", {}).get("version") or "") or None)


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
        models of the engine benchmark (`benchmark.MODELS`, the order of its
        tables and figures; another model after them by its name) and of
        `NATIVE_PATHS`.
    """
    found: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    models: dict[str, None] = {}
    for document in documents:
        if "task" not in document or document["corpus"]["name"] != corpus:
            continue
        model = str(document["model"]["id"])
        models.setdefault(model)
        found[model, document["engine"]["name"], m.row_path(document)] = document
    order = list(MODELS)
    result = []
    for model in sorted(
        models, key=lambda m: (order.index(m) if m in order else len(order), m)
    ):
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
                    version=_version(python) or _version(native),
                    comparable_to_core=all(
                        m.accompanying_checks_pass(doc.get("agreement") or {})
                        for doc in (native, python)
                    )
                    and (
                        engine == "core"
                        or m.strict_core_passed(
                            (native.get("agreement") or {}).get("core")
                        )
                    )
                    and (
                        engine != "opencor"
                        or m.timed_weights_equivalent(
                            native["simulation"].get("absolute_tolerances")
                        )
                        is True
                    ),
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
        if (
            pair.engine == "core"
            and pair.proven
            and pair.comparable_to_core
            and times is not None
        ):
            reference[pair.model] = times[0]
    result = {}
    for pair in found:
        times = pair.times(phase)
        base = reference.get(pair.model)
        if (
            times is None
            or base is None
            or not pair.proven
            or not pair.comparable_to_core
        ):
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


def _row(cells: Sequence[str]) -> str:
    """Get a row of a markdown table."""
    return "| " + " | ".join(cells) + " |"


def _prose(value: float) -> str:
    """Get a number of a sentence, three digits and the separators of thousands, e.g. `17,300`."""
    rounded = float(f"{value:.3g}")
    return f"{rounded:,.0f}" if rounded >= 1000 else f"{rounded:g}"


def _prose_ms(seconds: float) -> str:
    """Get seconds as milliseconds in a sentence, see `_prose`."""
    return _prose(seconds * 1e3)


def _ratio_range(values: Sequence[float]) -> str:
    """Get the range of ratios over models, e.g. `1.28 to 5.65`, or one ratio."""
    low, high = _prose(min(values)), _prose(max(values))
    return low if low == high else f"{low} to {high}"


def _list(items: Sequence[str]) -> str:
    """Join the items of a sentence, the last with `and`."""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


#: what the load of an engine does on its Python path against its native path
LOAD_STEPS: Final[dict[str, str]] = {
    "core": "sbmlsim-core through its Python bindings reads the SBML of the model and sets it up around the module the engine keeps compiled and instantiated, against the instantiation of the module on the Rust path.",
    "roadrunner": "roadrunner reads the symbols of the model in sbmlsim-compare beside the load from the cache of its JIT.",
    "amici": "AMICI imports the extension of the model and reads and transforms its SBML to find it in the cache, where the C++ path has the model linked in and only creates it.",
    "opencor": "OpenCOR loads the same CellML into libOpenCOR on both paths.",
    "copasi": "COPASI imports the same SBML and compiles the model on both paths; the Python path reads the symbols and the units of the model in sbmlsim-compare and shifts the comparisons of its triggers besides.",
}


def summary(found: Sequence[Pair]) -> list[str]:
    """Get what the tables of the native paths say, every number from the pairs.

    The sentences are written from the pairs, so they are the numbers of the
    tables below them on every run: the overhead of the bindings per
    simulation, on the smallest and on the largest model (by the time of
    sbmlsim-core native), the raw speed of the native paths against the Rust
    of sbmlsim-core and the overhead of the load.

    Args:
        found: the pairs; only proven ones are read.

    Returns:
        The lines of the bullets, an empty list without a proven pair of
        sbmlsim-core.
    """
    proven = [p for p in found if p.proven]
    core = {p.model: p for p in proven if p.engine == "core"}
    timed = {m: t for m, p in core.items() if (t := p.times("simulate")) is not None}
    if not timed:
        return []
    engines = [e for e in NATIVE_PATHS if any(p.engine == e for p in proven)]
    averaged = means(proven)
    smallest = min(timed, key=lambda m: timed[m][0])
    largest = max(timed, key=lambda m: timed[m][0])

    def on(model: str, engine: str) -> Pair | None:
        return next(
            (p for p in proven if p.model == model and p.engine == engine), None
        )

    added = [
        f"{_prose_ms(mean.difference)} ms to {engine_label(e)}"
        for e in engines
        if (mean := averaged.get((e, "simulate"))) is not None
    ]
    native, python = timed[smallest]
    large = [
        f"{_prose(r)} for {engine_label(e)}"
        for e in engines
        if (pair := on(largest, e)) is not None
        and (r := pair.ratio("simulate")) is not None
    ]
    overhead = [
        f"{_prose(mean.ratio)} for {engine_label(e)}"
        for e in engines
        if (mean := averaged.get((e, "simulate"))) is not None
    ]
    lines = [
        f"- **One simulation.** The Python layer adds {_list(added)} per simulation "
        "(the median over the models of `Python − native`). On the smallest model, "
        f"`{smallest}`, sbmlsim-core simulates in {_prose_ms(native)} ms in Rust and "
        f"{_prose_ms(python)} ms through its Python bindings, {_prose(python / native)} times; on the "
        f"largest, `{largest}`, Python ÷ native is {_list(large)}. The geometric "
        f"mean of the overhead over the models is {_list(overhead)}.",
    ]
    relative = relative_to_core(proven, "simulate")
    raw = []
    for engine in engines:
        if engine == "core":
            continue
        path = NATIVE_PATHS[engine]
        ratios = {
            m: r for (m, e, p), r in relative.items() if e == engine and p == path
        }
        if not ratios:
            continue
        faster = [f"`{m}`" for m, r in ratios.items() if r < 1]
        text = f"{engine_label(engine)}'s {PATH_LABELS[path]} takes {_ratio_range(list(ratios.values()))} times its time"
        if faster:
            text += f" (less on {_list(faster)})"
        raw.append(text)
    through = [
        f"`{m}`"
        for m in timed
        if (rr := relative.get((m, "roadrunner", "cpp"))) is not None
        and (py := relative.get((m, "core", "python"))) is not None
        and py < rr
    ]
    if raw:
        lines.append(
            "- **The raw speed.** Native against native, relative to the Rust of "
            f"sbmlsim-core on the same model: {_list(raw)}."
            + (
                " Even through its bindings sbmlsim-core is faster than roadrunner's "
                f"C++ on {_list(through)}."
                if through
                else ""
            )
        )
    loads = []
    for engine in engines:
        ratios = [
            r
            for p in proven
            if p.engine == engine and (r := p.ratio("load")) is not None
        ]
        if ratios:
            loads.append(f"{_ratio_range(ratios)} for {engine_label(engine)}")
    if loads:
        lines.append(
            "- **Loading a model.** The load is each package's own model set-up and "
            "not one operation of the engines: Python ÷ native of the load is "
            f"{_list(loads)}. "
            + " ".join(LOAD_STEPS[e] for e in engines if e in LOAD_STEPS)
        )
    return lines


def _overhead_table(found: Sequence[Pair], phase: str, title: str) -> list[str]:
    """Get the table of the overhead of the bindings in one phase."""
    lines = [
        f"#### {title}",
        "",
        _row(
            [
                "model",
                "engine",
                "native",
                "native ms",
                "Python ms",
                "Python ÷ native",
                "Python − native ms",
            ]
        ),
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for pair in found:
        times = pair.times(phase)
        native, python = times if times is not None else (None, None)
        model = pair.model if pair.proven else f"{pair.model} (not proven)"
        lines.append(
            _row(
                [
                    model,
                    engine_label(pair.engine),
                    PATH_LABELS[pair.native_path],
                    _ms(native),
                    _ms(python),
                    _ratio(pair.ratio(phase)),
                    _ms(pair.difference(phase)),
                ]
            )
        )
    averaged = means(found)
    for engine, path in NATIVE_PATHS.items():
        mean = averaged.get((engine, phase))
        if mean is None:
            continue
        lines.append(
            _row(
                [
                    f"**over {mean.models} {'model' if mean.models == 1 else 'models'}**",
                    engine_label(engine),
                    PATH_LABELS[path],
                    "",
                    "",
                    _ratio(mean.ratio),
                    _ms(mean.difference),
                ]
            )
        )
    return [*lines, ""]


def markdown(found: Sequence[Pair], jit: Sequence[JitPair] = ()) -> str:
    """Get the tables of the native paths, the Python bindings and the JIT of sbmlsim-core, see the module."""
    said = summary(found)
    lines = [
        *(
            [
                "What the tables say, for the run of the tables above (the same "
                "machine, CPUs and day):",
                "",
                *said,
                "",
            ]
            if said
            else []
        ),
        "### The overhead of the Python bindings",
        "",
        *_overhead_table(found, "simulate", "Simulate: Python ÷ native"),
        *_overhead_table(found, "load", "Load: Python ÷ native"),
        "### Relative to sbmlsim-core native",
        "",
        "Cross-engine ratios require a passing native comparison with sbmlsim-core. OpenCOR also requires equivalent timed physical tolerance weights.",
        "",
        "| model | engine | path | simulate | load |",
        "|---|---|---|---:|---:|",
    ]
    phases = ("simulate", "load")
    relative = {phase: relative_to_core(found, phase) for phase in phases}
    keys = list(dict.fromkeys(key for phase in phases for key in relative[phase]))
    for model, engine, path in keys:
        cells = [model, engine_label(engine), PATH_LABELS[path]]
        cells += [
            _ratio(relative[phase].get((model, engine, path))) for phase in phases
        ]
        lines.append(_row(cells))
    relative_mean = {phase: relative_means(found, phase) for phase in phases}
    for engine, native in NATIVE_PATHS.items():
        for path in (native, "python"):
            shown = [relative_mean[phase].get((engine, path)) for phase in phases]
            if not any(shown):
                continue
            count = max(mean.models for mean in shown if mean is not None)
            lines.append(
                _row(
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
            )
    left_out = sorted(
        {f"{p.model} ({engine_label(p.engine)})" for p in found if not p.proven}
    )
    lines += [
        "",
        "- `native` is the native path of the engine: the Rust crates of sbmlsim-core, the C++ API of libroadrunner, the generated C++ of the model with the C++ runtime of AMICI, the C++ library of libOpenCOR and a build of COPASI from the source of the wheel of python-copasi, see [Native benchmarks](native.md#copasi).",
        "- `simulate` is the timed simulation of the model, at the settings of a run. `load` is a compiled model made ready to simulate: on the Python path `load_model` of the engine, which finds the model compiled, and on the native path the instantiation of the compiled module (sbmlsim-core), the load from the cache of the JIT (roadrunner) and the creation of the generated model (AMICI); for OpenCOR both paths are the load of the CellML in libOpenCOR with its instantiation (`instantiate`), which compiles the model, and the conversion of the SBML to CellML by sbml2cellml, which only the Python path runs, is no part of it.",
        "- `Python ÷ native` is the overhead of the bindings, how many times the native time the Python path takes, and `Python − native` what they add per call in milliseconds. The rows `over n models` are the geometric mean of the ratios over the models, the mean of ratios, and the median of the differences.",
        "- The last table puts every path of every engine relative to sbmlsim-core native (Rust) on the same model and phase, which is exactly 1; its rows `geometric mean` are the geometric mean over the models.",
        "- A pair enters only when its native path agreed with its Python path bit for bit, the proof that both ran the same build on the same work (`agreement.python` of the native measurement, written by `native check`)"
        + (
            f"; not proven, and left out of the means: {', '.join(left_out)}."
            if left_out
            else "."
        ),
        "",
        *jit_markdown(jit),
    ]
    return "\n".join(lines).rstrip("\n") + "\n"


#: the row of the JIT of the core beside the row of its native C model, by path
JIT_ROWS: Final[dict[str, str]] = {"python": "python-jit", "rust": "rust-jit"}

#: the phases the JIT is compared with the native C model on
JIT_PHASES: Final = ("compile", "instantiate", "simulate")


@dataclass(frozen=True)
class JitPair:
    """The native C model and the JIT of sbmlsim-core on one model and path.

    Attributes:
        model: the id of the model.
        path: the path, `python` or `rust`.
        native_c: the medians of the phases of the native C model, in seconds.
        jit: the medians of the phases of the JIT, in seconds.
        proven: whether the JIT agreed with its reference bit for bit (the
            native C model on the Python path, the Python path of the JIT on
            the Rust path), the proof that both ran the same work.
    """

    model: str
    path: str
    native_c: dict[str, float]
    jit: dict[str, float]
    proven: bool

    def ratio(self, phase: str) -> float | None:
        """Get the time of the JIT over the one of the native C model of a phase."""
        native, jit = self.native_c.get(phase), self.jit.get(phase)
        if native is None or jit is None or native <= 0:
            return None
        return jit / native


def jit_pairs(
    documents: Iterable[Mapping[str, Any]], corpus: str = CORPUS
) -> list[JitPair]:
    """Get the native C model and the JIT of sbmlsim-core on every model and path of a corpus.

    Returns:
        A pair per model and path with both rows, in the order of the models
        of the engine benchmark and of `JIT_ROWS`.
    """
    found: dict[tuple[str, str], Mapping[str, Any]] = {}
    models: dict[str, None] = {}
    for document in documents:
        if (
            "task" not in document
            or document["corpus"]["name"] != corpus
            or document["engine"]["name"] != "core"
        ):
            continue
        model = str(document["model"]["id"])
        models.setdefault(model)
        found[model, m.row_path(document)] = document
    order = list(MODELS)
    result = []
    for model in sorted(
        models, key=lambda m: (order.index(m) if m in order else len(order), m)
    ):
        for path, row in JIT_ROWS.items():
            native, jit = found.get((model, path)), found.get((model, row))
            if native is None or jit is None:
                continue
            result.append(
                JitPair(
                    model=model,
                    path=path,
                    native_c=_medians(native),
                    jit=_medians(jit),
                    proven=_proven(jit),
                )
            )
    return result


def jit_markdown(found: Sequence[JitPair]) -> list[str]:
    """Get the table of the JIT of sbmlsim-core against its native C model, see the module."""
    if not found:
        return []
    lines = [
        "### The JIT of sbmlsim-core against its native C model",
        "",
        "| model | path | "
        + " | ".join(
            f"{phase} C ms | {phase} JIT ms | {phase} JIT ÷ C" for phase in JIT_PHASES
        )
        + " |",
        "|---|---|" + "---:|" * (3 * len(JIT_PHASES)),
    ]
    for pair in found:
        cells = [pair.model, PATH_LABELS[pair.path]]
        for phase in JIT_PHASES:
            cells += [
                _ms(pair.native_c.get(phase)),
                _ms(pair.jit.get(phase)),
                _ratio(pair.ratio(phase)) if pair.proven else "",
            ]
        lines.append(_row(cells))
    for path in JIT_ROWS:
        proven = [p for p in found if p.path == path and p.proven]
        means = []
        for phase in JIT_PHASES:
            ratios = [r for p in proven if (r := p.ratio(phase)) is not None]
            means.append(_ratio(geometric_mean(ratios)) if ratios else "")
        if any(means):
            lines.append(
                _row(
                    [
                        f"**geometric mean of {len(proven)}**",
                        PATH_LABELS[path],
                        *(cell for mean in means for cell in ("", "", mean)),
                    ]
                )
            )
    left_out = sorted(
        {f"{p.model} ({PATH_LABELS[p.path]})" for p in found if not p.proven}
    )
    lines += [
        "",
        "- `C` is the native C model, generated by sbmlsim-core and compiled by the C compiler of the machine into a library; `JIT` the same functions compiled in the process by the JIT of sbmlsim-core (Cranelift), the default of sbmlsim. `compile` is the compilation of the model from its SBML in an empty cache (C) or a fresh runtime (JIT), `instantiate` the instantiation of the compiled model and `simulate` the timed simulation.",
        "- A ratio is shown only where the JIT agreed with its reference bit for bit and with the same solver counters (`agreement.python` of its measurement, written by `native check`)"
        + (f"; not proven: {', '.join(left_out)}." if left_out else "."),
        "",
    ]
    return lines


def write_page(found: Sequence[Pair], page: Path, jit: Sequence[JitPair] = ()) -> None:
    """Write the tables of the native paths into the page of the benchmark, between `START` and `END`.

    Args:
        found: the pairs of the native and the Python path of every engine.
        page: the page.
        jit: the pairs of the native C model and the JIT of sbmlsim-core.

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
        f"{head}{START}\n\n{wrapped(markdown(found, jit))}\n{END}{tail}",
        encoding="utf-8",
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
    line at 1. The row of an engine carries the version its paths were
    measured at (`figure_label`), so a figure says on its own which versions
    it compares.

    Returns:
        The files written.

    Raises:
        ValueError: for pairs without a proven time.
    """
    from sbmlsim_core.chart import Chart

    proven = [p for p in found if p.proven and p.times("simulate") is not None]
    if not proven:
        raise ValueError("No pair of paths was proven to measure the same simulation.")
    models = list(dict.fromkeys(p.model for p in proven))
    engines = [e for e in NATIVE_PATHS if any(p.engine == e for p in proven)]
    versions = {p.engine: p.version for p in proven}
    names = [figure_label(e, versions) for e in engines]
    rows_of = dict(zip(engines, names, strict=True))
    times_path, means_path = figure_paths(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    columns = min(len(models), 3)
    rows = -(-len(models) // columns)
    chart = Chart(
        width=FIGURE_WIDTH,
        height=70 + (100 + 30 * len(engines)) * rows,
        title="One simulation, native (hollow) and through Python (filled)",
        rows=rows,
        columns=columns,
        wspace=0.12,
        hspace=0.5,
        fonts=FIGURE_FONTS,
        legends=[
            {"groups": ["native", "python"], "position": "bottom", "frame": False}
        ],
    )
    for k, model in enumerate(models):
        values = [
            t for p in proven if p.model == model for t in p.times("simulate") or ()
        ]
        plot = chart.plot(
            k // columns,
            k % columns,
            title=model,
            x=log_axis(values, "time", seconds_tick, margin=1.6),
            y=engine_axis(names, labelled=k % columns == 0),
            legend=k == 0,
        )
        for pair in proven:
            if pair.model != model:
                continue
            times = pair.times("simulate")
            assert times is not None
            native, python = times
            row = rows_of[pair.engine]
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
        width=FIGURE_WIDTH,
        height=60 + 100 + 30 * len(engines) + 30,
        title=f"The geometric mean over the {len(models)} models",
        columns=3,
        wspace=0.12,
        fonts=FIGURE_FONTS,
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
            x=log_axis(
                ratios, "Python ÷ native", ratio_tick, around_one=True, margin=1.6
            ),
            y=engine_axis(names, labelled=column == 0),
            legend=column == 0,
        )
        _rule(plot, "no overhead = 1×", "no-overhead")
        for engine in engines:
            mean = averaged.get((engine, phase))
            if mean is not None:
                _dot(plot, mean.ratio, rows_of[engine], engine, False, None)
    shown = [mean.ratio for mean in relative.values()]
    plot = chart.plot(
        0,
        2,
        title="simulate: relative to Rust",
        x=log_axis(
            shown,
            "÷ sbmlsim-core (Rust)",
            ratio_tick,
            around_one=True,
            margin=1.6,
        ),
        y=engine_axis(names, labelled=False),
        legend=True,
    )
    _rule(plot, "sbmlsim-core (Rust) = 1×", "core")
    for engine in engines:
        for path_name in (NATIVE_PATHS[engine], "python"):
            mean = relative.get((engine, path_name))
            if mean is not None:
                native = path_name != "python"
                label = None
                if engine == engines[0]:
                    label = "native (Rust, C++)" if native else "Python bindings"
                _dot(plot, mean.ratio, rows_of[engine], engine, native, label)
    chart.save(means_path, dpi=dpi)
    return [times_path, means_path]
