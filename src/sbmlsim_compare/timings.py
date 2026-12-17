"""The timing phases every engine and path is compared in: compile, load and simulate.

The measurements record the phases each path measures (`load`,
`first_compile`, `compile`, `instantiate`, `runtime`, `simulate`, ...), which
are not the same steps for every engine: sbmlsim-core generates and compiles a native
C model, roadrunner compiles the model with
its LLJIT inside its first load, COPASI compiles it on every load and AMICI
generates and builds its C++ before the measurement. The comparison of the
engines takes three phases every engine has in some form, `compile`, `load`
and `simulate`, and the sums a user waits for, `load + simulate` (a model
which is compiled already) and `compile + load + simulate` (a model seen for
the first time), in the order of `PHASES`, the simulation first, which matters
most.

`PHASE_TABLE` defines every phase of every engine and path from the measured
phases: a phase is the sum of the medians of the measured phases it names
(`sum`), or it is not separable from another phase of the engine or not
measured (`not`, with the reason). A sum is the sum of the medians of its
measured parts, not a measurement of its own. There are two tables: `warm`,
for the benchmarks (the Python benchmark of the engines, the corpus
`benchmark`, and the native benchmark), which measure every phase in rounds
of timed calls after warm ups, and `cold`, for the runs of the corpora, which
time one load of a model, which compiles it, and one simulation (`table_of`).
An engine and path the table does not name takes the entry `*`, so a new
engine is compared in every phase it measures without an entry of its own.

The dashboard (`docs/dashboard/data.js`) carries the same table as
`PHASE_TABLE`, for the runs published before the phases were, which
`tests/test_timings.py` keeps equal to this one; it computes the times
relative to a reference and the trend lines of the scatter plots as
`relative_stats` and `trend` do here, on the shared vectors of
`tests/data/timing_vectors.json`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Final

from sbmlsim_compare import measurement as m

#: the phases of the comparison, in the order of the dashboard
PHASES: Final[tuple[str, ...]] = (
    "simulate",
    "load_simulate",
    "compile_load_simulate",
    "compile",
    "load",
)

#: the names of the phases as the dashboard shows them
PHASE_LABELS: Final[dict[str, str]] = {
    "simulate": "Simulate",
    "load_simulate": "Load + simulate",
    "compile_load_simulate": "Compile + load + simulate",
    "compile": "Compile",
    "load": "Load",
}

#: the parts of an entry of the table: the three phases and the time of a
#: model seen for the first time before its simulation, which `compile + load +
#: simulate` adds the simulation to
PARTS: Final[tuple[str, ...]] = ("compile", "load", "simulate", "compile_load")

#: an engine and path every time is taken relative to without a choice
REFERENCE: Final = "core/python"

#: the reasons a phase has no time of its own
NOT_SEPARABLE: Final = "separable"
NOT_MEASURED: Final = "measured"

_SIMULATE: Final = {
    "sum": ["simulate"],
    "what": "one simulation of a loaded model",
}

#: the phases of every engine and path by the measured phases, see the module
PHASE_TABLE: Final[dict[str, dict[str, dict[str, dict[str, Any]]]]] = {
    "warm": {
        "core/python": {
            "compile": {
                "sum": ["compile"],
                "what": "one cold SBML-to-C build and shared-library load in a fresh cache; historical Wasmtime runs compiled SBML to WebAssembly",
            },
            "load": {
                "sum": ["load"],
                "what": "load_model of sbmlsim with compiled model code cached in the process: read the SBML and set up the model",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "Simulator.simulate of sbmlsim: the plan, the request, the integration and the result",
            },
            "compile_load": {
                "sum": ["compile", "instantiate", "load"],
                "what": "the compilation, the instantiation and the load",
            },
        },
        "core/rust": {
            "compile": {
                "sum": ["compile"],
                "what": "one cold SBML-to-C build and shared-library load in a fresh cache; historical Wasmtime runs compiled SBML to WebAssembly",
            },
            "load": {
                "sum": ["instantiate"],
                "what": "bind the native C library to a new native engine instance; historical Wasmtime runs loaded the compiled module",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the request of the simulation integrated on the native engine",
            },
            "compile_load": {
                "sum": ["compile", "instantiate"],
                "what": "the compilation and the instantiation",
            },
        },
        "core/python-jit": {
            "compile": {
                "sum": ["compile"],
                "what": "one compilation of the SBML by the JIT of sbmlsim-core (Cranelift) in a fresh runtime, which compiles the model again in every process",
            },
            "load": {
                "sum": ["load"],
                "what": "load_model of sbmlsim on the JIT with the model compiled in the process: read the SBML and set up the model",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "Simulator.simulate of sbmlsim on the JIT: the plan, the request, the integration and the result",
            },
            "compile_load": {
                "sum": ["compile", "instantiate", "load"],
                "what": "the compilation, the instantiation and the load",
            },
        },
        "core/rust-jit": {
            "compile": {
                "sum": ["compile"],
                "what": "one compilation of the SBML by the JIT of sbmlsim-core (Cranelift) in the process, without a C compiler",
            },
            "load": {
                "sum": ["instantiate"],
                "what": "bind the functions the JIT compiled to a new native engine instance",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the request of the simulation integrated on the native engine",
            },
            "compile_load": {
                "sum": ["compile", "instantiate"],
                "what": "the compilation and the instantiation",
            },
        },
        "core/wasm-chromium": {
            "compile": {
                "sum": ["compile"],
                "what": "one compilation of the SBML by compiler.wasm of the npm package of sbmlsim-core and of its model.wasm by V8 in headless Chromium",
            },
            "load": {
                "sum": ["instantiate"],
                "what": "instantiate the compiled model with its description on the engine of sbmlsim-core in WebAssembly",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the request of the simulation integrated by the engine of sbmlsim-core in WebAssembly in V8 in headless Chromium",
            },
            "compile_load": {
                "sum": ["compile", "instantiate"],
                "what": "the compilation and the instantiation",
            },
        },
        "core/wasm-node": {
            "compile": {
                "sum": ["compile"],
                "what": "one compilation of the SBML by compiler.wasm of the npm package of sbmlsim-core and of its model.wasm by V8 in Node",
            },
            "load": {
                "sum": ["instantiate"],
                "what": "instantiate the compiled model with its description on the engine of sbmlsim-core in WebAssembly",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the request of the simulation integrated by the engine of sbmlsim-core in WebAssembly in V8 in Node",
            },
            "compile_load": {
                "sum": ["compile", "instantiate"],
                "what": "the compilation and the instantiation",
            },
        },
        "roadrunner/*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "the LLJIT of roadrunner compiles the model inside its first load",
            },
            "load": {
                "sum": ["load"],
                "what": "the load of a model roadrunner compiled before, from its cache",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the segments of the plan integrated by roadrunner",
            },
            "compile_load": {
                "sum": ["first_compile"],
                "what": "the first load of the model, in which the LLJIT compiles it",
            },
        },
        "copasi/*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "COPASI compiles the model on every load",
            },
            "load": {
                "sum": ["load"],
                "what": "the load of the model, which compiles it",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the segments of the plan integrated by COPASI",
            },
            "compile_load": {
                "sum": ["load"],
                "what": "the load, which compiles the model",
            },
        },
        "amici/*": {
            "compile": {
                "not": NOT_MEASURED,
                "what": "AMICI generates and builds the C++ of the model (minutes) before the measurement, into its cache",
            },
            "load": {
                "sum": ["load"],
                "what": "the import of the compiled model (Python), the creation of the generated model (C++)",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the calls of the simulation into AMICI",
            },
            "compile_load": {
                "not": NOT_MEASURED,
                "what": "the generation and the build of the C++ of the model are not measured",
            },
        },
        "opencor/cpp": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML",
            },
            "load": {
                "sum": ["instantiate"],
                "what": "the load of the CellML the Python path converted into libOpenCOR with its instantiation, which compiles the model; the conversion by sbml2cellml runs on the Python path only",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the runs of libOpenCOR of the simulation, replayed with its C++ library",
            },
            "compile_load": {
                "sum": ["instantiate"],
                "what": "the load of the CellML, which compiles the model",
            },
        },
        "opencor/*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML",
            },
            "load": {
                "sum": ["load"],
                "what": "the conversion of the SBML to CellML by sbml2cellml (convert) and the load of the CellML in libOpenCOR with its instantiation, which compiles the model (instantiate); every load converts and compiles, there is no cache",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the segments of the plan integrated by libOpenCOR, runs of its uniform time course",
            },
            "compile_load": {
                "sum": ["load"],
                "what": "the load, which converts and compiles the model",
            },
        },
        "*": {
            "compile": {"sum": ["compile"], "what": "the compilation of the model"},
            "load": {"sum": ["load"], "what": "the load of the model"},
            "simulate": _SIMULATE,
            "compile_load": {
                "sum": ["first_compile"],
                "what": "the first load of the model, which compiles it",
            },
        },
    },
    "cold": {
        "opencor/*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "libOpenCOR generates and compiles the code of the model inside its load, the instantiation of the CellML",
            },
            "load": {
                "sum": ["load"],
                "what": "the one load of the model: the conversion of the SBML to CellML by sbml2cellml (convert) and the load of the CellML in libOpenCOR, which compiles it (instantiate), as every load of OpenCOR",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the first simulation of the loaded model",
            },
            "compile_load": {
                "sum": ["load"],
                "what": "the one load of the model, which converts and compiles it",
            },
        },
        "amici/*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "a corpus run times one load of a model, which includes its compilation",
            },
            "load": {
                "not": NOT_SEPARABLE,
                "what": "a corpus run times one load of a model, which includes its compilation",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the first simulation of the loaded model",
            },
            "compile_load": {
                "not": NOT_MEASURED,
                "what": "the corpora take most models of AMICI from the cache of compiled models of the workflow, so its load is no compilation",
            },
        },
        "*": {
            "compile": {
                "not": NOT_SEPARABLE,
                "what": "a corpus run times one load of a model, which includes its compilation",
            },
            "load": {
                "not": NOT_SEPARABLE,
                "what": "a corpus run times one load of a model, which includes its compilation",
            },
            "simulate": {
                "sum": ["simulate"],
                "what": "the first simulation of the loaded model",
            },
            "compile_load": {
                "sum": ["load"],
                "what": "the one load of the model, which compiles it",
            },
        },
    },
}


def table_of(corpus: str, kind: str) -> str:
    """Get the table of a dataset: `warm` for the benchmarks, `cold` for the runs of the corpora.

    Args:
        corpus: the corpus of the dataset, e.g. `benchmark`, `biomodels` or
            `sweep-128`, a count of the sweep over the output times, whose
            simulations are warm as the ones of the benchmark are.
        kind: the kind of the dataset, `corpus` or `native`.

    Returns:
        The key of `PHASE_TABLE`.
    """
    from sbmlsim_compare.benchmark import is_sweep

    warm = kind == "native" or corpus == "benchmark" or is_sweep(corpus)
    return "warm" if warm else "cold"


def entry_of(table: str, engine: str, path: str) -> dict[str, dict[str, Any]]:
    """Get the definition of the parts of an engine and path in a table.

    Args:
        table: `warm` or `cold`.
        engine: the engine, e.g. `roadrunner`.
        path: the path, e.g. `cpp`.

    Returns:
        The entry of `engine/path`, else of `engine/*`, else of `*`.
    """
    entries = PHASE_TABLE[table]
    for key in (f"{engine}/{path}", f"{engine}/*", "*"):
        if key in entries:
            return entries[key]
    raise KeyError(key)  # pragma: no cover - every table has `*`


def _sum(sources: Sequence[str], timings: Mapping[str, float | None]) -> float | None:
    """Get the sum of the measured phases, `None` when one of them has no positive time."""
    total = 0.0
    for source in sources:
        value = timings.get(source)
        if value is None or not math.isfinite(value) or value <= 0:
            return None
        total += value
    return total


def _part(entry: Mapping[str, Mapping[str, Any]], part: str) -> list[str] | None:
    """Get the measured phases of a part, `None` for a part which is not available."""
    sources = entry[part].get("sum")
    return list(sources) if sources is not None else None


def phase_times(
    timings: Mapping[str, float | None], entry: Mapping[str, Mapping[str, Any]]
) -> dict[str, float | None]:
    """Get the times of the phases of a measurement from its measured phases.

    Args:
        timings: the median of every measured phase in seconds, e.g.
            `{"load": 0.002, "simulate": 0.01}`.
        entry: the definition of its engine and path (`entry_of`).

    Returns:
        The time of every phase of `PHASES`, `None` for a phase which is not
        available or whose measured phases are not all there; a sum is the sum
        of the medians of its parts.
    """
    parts: dict[str, float | None] = {}
    for part in PARTS:
        sources = _part(entry, part)
        parts[part] = None if sources is None else _sum(sources, timings)

    def plus(a: float | None, b: float | None) -> float | None:
        return None if a is None or b is None else a + b

    return {
        "simulate": parts["simulate"],
        "load_simulate": plus(parts["load"], parts["simulate"]),
        "compile_load_simulate": plus(parts["compile_load"], parts["simulate"]),
        "compile": parts["compile"],
        "load": parts["load"],
    }


#: the parts every phase of `PHASES` is the sum of
PHASE_PARTS: Final[dict[str, tuple[str, ...]]] = {
    "simulate": ("simulate",),
    "load_simulate": ("load", "simulate"),
    "compile_load_simulate": ("compile_load", "simulate"),
    "compile": ("compile",),
    "load": ("load",),
}


def phase_definitions(
    table: str, measured: Mapping[tuple[str, str], Iterable[Mapping[str, float | None]]]
) -> dict[str, dict[str, dict[str, Any]]]:
    """Get the definition of every phase of every engine and path of a dataset.

    A phase is `{"sum": [...measured phases]}`, or `{"not": "separable" |
    "measured", "why": ...}` when the table has no time for it or when no
    measurement of the engine and path records the phases it is the sum of.

    Args:
        table: `warm` or `cold` (`table_of`).
        measured: the measured timings of every measurement by its engine and
            path.

    Returns:
        The definitions by `engine/path` and phase.
    """
    definitions: dict[str, dict[str, dict[str, Any]]] = {}
    for (engine, path), timings in measured.items():
        timings = list(timings)
        entry = entry_of(table, engine, path)
        phases: dict[str, dict[str, Any]] = {}
        for phase, parts in PHASE_PARTS.items():
            sources: list[str] = []
            missing: dict[str, Any] | None = None
            for part in parts:
                spec = entry[part]
                if "not" in spec:
                    missing = {"not": spec["not"], "why": spec["what"]}
                    break
                if not any(_sum(spec["sum"], t) is not None for t in timings):
                    missing = {
                        "not": NOT_MEASURED,
                        "why": f"no measurement records {' and '.join(spec['sum'])}",
                    }
                    break
                sources.extend(spec["sum"])
            phases[phase] = missing or {"sum": sources}
        definitions[f"{engine}/{path}"] = phases
    return definitions


#: the names of the paths as the dashboard shows them, `PATH_NAMES` of
#: `docs/dashboard/timings.js`
PATH_NAMES: Final[dict[str, str]] = {
    "python": "Python",
    "python-jit": "Python, JIT",
    "rust": "Rust",
    "rust-jit": "Rust, JIT",
    "cpp": "C++",
    "wasm-chromium": "WebAssembly, Chromium",
    "wasm-node": "WebAssembly, Node",
}

#: the marker of the start of the table of the phases in the page of the benchmark
DEFINITIONS_START: Final = (
    "<!-- what the phases measure, written by `scripts/benchmark/page.py` -->"
)

#: the marker of its end
DEFINITIONS_END: Final = "<!-- the end of what the phases measure -->"

#: the engines and their paths in the order of the dashboard
_ORDER: Final = ("core", "roadrunner", "copasi", "amici", "opencor")
_PATH_ORDER: Final = (
    "python",
    "python-jit",
    "rust",
    "rust-jit",
    "cpp",
    "wasm-chromium",
    "wasm-node",
)


def measured_timings(
    documents: Iterable[Mapping[str, Any]],
) -> dict[tuple[str, str], list[dict[str, float | None]]]:
    """Get the medians of the measured phases of measurements by their engine and path.

    Args:
        documents: measurement JSON.

    Returns:
        The medians of every measurement in seconds, by engine and path, as
        `phase_definitions` reads them.
    """
    measured: dict[tuple[str, str], list[dict[str, float | None]]] = {}
    for document in documents:
        timings = {
            phase: timing.get("median")
            for phase, timing in document.get("timings", {}).items()
        }
        key = (str(document["engine"]["name"]), m.row_path(document))
        measured.setdefault(key, []).append(timings)
    return measured


def definitions_markdown(
    definitions: Mapping[str, Mapping[str, Mapping[str, Any]]],
) -> str:
    """Get the table of what every phase of every engine and path measures, as the dashboard shows it.

    The table is the one the dashboard shows as "What the phases measure"
    (`definitionsTable` of `docs/dashboard/app.js`): a row per engine and
    path, a column per phase of `PHASES`, the sum of the measured phases a
    phase is, or that it has no time, with the reason below the table.

    Args:
        definitions: the definitions by `engine/path` and phase, see
            `phase_definitions`.

    Returns:
        The markdown table and the reasons of the phases without a time.
    """
    # imported here: the timings are read by the dashboard data without the palette
    from sbmlsim_compare.palette import engine_name

    def key(group: str) -> tuple[int, int, str]:
        engine, path = group.split("/")
        return (
            _ORDER.index(engine) if engine in _ORDER else len(_ORDER),
            _PATH_ORDER.index(path) if path in _PATH_ORDER else len(_PATH_ORDER),
            group,
        )

    def kind(definition: Mapping[str, Any]) -> str:
        return "not separable" if definition["not"] == NOT_SEPARABLE else "not measured"

    lines = [
        "| engine and path | " + " | ".join(PHASE_LABELS[p] for p in PHASES) + " |",
        "|---" * (len(PHASES) + 1) + "|",
    ]
    # the paths of an engine which have no time of a phase for one reason
    reasons: dict[tuple[str, str, str, str], list[str]] = {}
    for group in sorted(definitions, key=key):
        engine, path = group.split("/")
        name = f"{engine_name(engine)} ({PATH_NAMES.get(path, path)})"
        cells = []
        for phase in PHASES:
            definition = definitions[group][phase]
            if "not" in definition:
                cells.append(kind(definition))
                reasons.setdefault(
                    (phase, engine, kind(definition), definition["why"]), []
                ).append(PATH_NAMES.get(path, path))
            else:
                # plain words, which wrap between them in a narrow column
                cells.append(" + ".join(definition["sum"]))
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    notes = [
        f"- {PHASE_LABELS[phase]} of {engine_name(engine)} ({', '.join(paths)}) is "
        f"{what}: {why}."
        for (phase, engine, what, why), paths in reasons.items()
    ]
    return "\n".join([*lines, "", *notes]) + "\n"


def geometric_mean(values: Sequence[float]) -> float | None:
    """Get the geometric mean of positive numbers, `None` for none."""
    if not values:
        return None
    return math.exp(math.fsum(math.log(v) for v in values) / len(values))


def median(values: Sequence[float]) -> float | None:
    """Get the median of numbers, `None` for none."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def relative_times(
    times: Mapping[str, float | None], reference: Mapping[str, float | None]
) -> dict[str, float]:
    """Get the times of the models of a series relative to the reference on the same models.

    Args:
        times: the time of every model of the series.
        reference: the time of every model of the reference.

    Returns:
        `time / reference time` of every model which both have a positive time.
    """
    ratios = {}
    for model, time in times.items():
        base = reference.get(model)
        if time is not None and base is not None and time > 0 and base > 0:
            ratios[model] = time / base
    return ratios


def relative_stats(ratios: Iterable[float]) -> dict[str, Any]:
    """Get the models, the geometric mean and the median of times relative to a reference.

    Args:
        ratios: the relative times, every one positive and finite.

    Returns:
        `{"models": n, "geometric_mean": ..., "median": ...}`, the means
        `None` for no ratio.
    """
    values = list(ratios)
    return {
        "models": len(values),
        "geometric_mean": geometric_mean(values),
        "median": median(values),
    }


#: the least points a trend line is fitted to, at two sizes at least
TREND_POINTS: Final = 3


def trend(points: Iterable[tuple[float, float]]) -> dict[str, Any] | None:
    """Fit the trend of times over the size of the models in log-log space.

    The least squares line of `log10(time)` over `log10(size)`: its slope is
    the exponent the time scales with the size, `time ≈ 10^intercept *
    size^slope`.

    Args:
        points: `(size, time)` pairs; a pair which is not positive is left
            out.

    Returns:
        `{"slope", "intercept", "points", "low", "high"}` (the sizes it spans),
        `None` for fewer than `TREND_POINTS` points or a single size.
    """
    xs: list[float] = []
    ys: list[float] = []
    for x, y in points:
        if x > 0 and y > 0 and math.isfinite(x) and math.isfinite(y):
            xs.append(math.log10(x))
            ys.append(math.log10(y))
    if len(xs) < TREND_POINTS:
        return None
    mx = math.fsum(xs) / len(xs)
    my = math.fsum(ys) / len(ys)
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return None
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    slope = sxy / sxx
    return {
        "slope": slope,
        "intercept": my - slope * mx,
        "points": len(xs),
        "low": 10 ** min(xs),
        "high": 10 ** max(xs),
    }
