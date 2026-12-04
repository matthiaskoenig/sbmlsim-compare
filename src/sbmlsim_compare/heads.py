"""The releases of the engines and the heads of their development branches, side by side.

The benchmark machine measures the engines on their newest releases (the
weekly run, the headline of the page of the benchmark) and, by hand, on the
heads of their development branches built from source (`engines: develop`
of the workflow `benchmark`, `scripts/benchmark/run.sh`): sbmlsim-core,
libroadrunner and AMICI each with their native path from the same commit,
COPASI at its release. `markdown` puts the two runs next to each other: the
exact version of every engine and path (the commit of a build from source),
the overhead of the Python bindings and every path relative to sbmlsim-core
native (`sbmlsim_compare.overhead`, the native benchmark), and every engine
relative to sbmlsim-core in the engine benchmark (`benchmark.relative_means`),
each the geometric mean over the models as the tables of the releases have
it. `write_page` writes them between the markers `START` and `END` of the
page of the benchmark, after the tables of the releases, which stay the
headline.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare import benchmark, overhead

#: the marker of the start of the tables in the page of the benchmark
START: Final = "<!-- the releases and the development heads, written by `scripts/benchmark/page.py` -->"

#: the marker of their end
END: Final = "<!-- the end of the development heads -->"

#: the engines and paths in the order of the tables
ROWS: Final[tuple[tuple[str, str], ...]] = (
    ("core", "python"),
    ("core", "rust"),
    ("roadrunner", "python"),
    ("roadrunner", "cpp"),
    ("copasi", "python"),
    ("amici", "python"),
    ("amici", "cpp"),
)


@dataclass(frozen=True)
class Run:
    """The measurements of one run of the benchmark machine.

    Attributes:
        engine: the measurement JSON of its engine benchmark.
        native: the measurement JSON of its native benchmark.
    """

    engine: Sequence[Mapping[str, Any]]
    native: Sequence[Mapping[str, Any]]

    def measured(self) -> str | None:
        """Get the UTC day of its last measurement, `None` without one."""
        days = [str(d["created"])[:10] for d in (*self.engine, *self.native)]
        return max(days) if days else None

    def versions(self) -> dict[tuple[str, str], str]:
        """Get the version of every engine and path it measured, with the commit of a build from source."""
        found: dict[tuple[str, str], set[str]] = {}
        for document in (*self.engine, *self.native):
            version = document["engine"].get("version")
            if version:
                key = (str(document["engine"]["name"]), str(document["path"]))
                found.setdefault(key, set()).add(str(version))
        return {key: ", ".join(sorted(v)) for key, v in found.items()}


def _ratio(value: float | None) -> str:
    """Get a ratio in a table, empty without one."""
    return "" if value is None else f"{value:.3g}"


def _ms(seconds: float | None) -> str:
    """Get seconds as milliseconds in a table, empty without."""
    return "" if seconds is None else f"{seconds * 1e3:.3g}"


def markdown(release: Run, develop: Run) -> str:
    """Get the tables of the releases and the development heads, see the module."""
    release_day, develop_day = release.measured(), develop.measured()
    lines = [
        f"The releases were measured on {release_day}, the development heads on {develop_day}, on the same machine and CPUs.",
        "",
        "### The engines",
        "",
        "| engine | path | releases | development heads |",
        "|---|---|---|---|",
    ]
    versions = (release.versions(), develop.versions())
    for engine, path in ROWS:
        cells = [
            versions[0].get((engine, path), ""),
            versions[1].get((engine, path), ""),
        ]
        if any(cells):
            lines.append(
                f"| {overhead.engine_label(engine)} | {overhead.PATH_LABELS[path]} | {cells[0]} | {cells[1]} |"
            )
    pairs = (overhead.pairs(release.native), overhead.pairs(develop.native))
    means = tuple(overhead.means(p) for p in pairs)
    lines += [
        "",
        "### The overhead of the Python bindings",
        "",
        "| engine | native | simulate Python ÷ native, releases | simulate Python ÷ native, development heads | simulate Python − native ms, releases | simulate Python − native ms, development heads | load Python ÷ native, releases | load Python ÷ native, development heads |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for engine, path in overhead.NATIVE_PATHS.items():
        simulate = [m.get((engine, "simulate")) for m in means]
        load = [m.get((engine, "load")) for m in means]
        if not any(simulate) and not any(load):
            continue
        cells = [
            *(_ratio(None if x is None else x.ratio) for x in simulate),
            *(_ms(None if x is None else x.difference) for x in simulate),
            *(_ratio(None if x is None else x.ratio) for x in load),
        ]
        lines.append(
            f"| {overhead.engine_label(engine)} | {overhead.PATH_LABELS[path]} | "
            + " | ".join(cells)
            + " |"
        )
    relative = tuple(
        {phase: overhead.relative_means(p, phase) for phase in overhead.PHASE_NAMES}
        for p in pairs
    )
    lines += [
        "",
        "### Relative to sbmlsim-core native",
        "",
        "| engine | path | simulate, releases | simulate, development heads | load, releases | load, development heads |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for engine, native in overhead.NATIVE_PATHS.items():
        for path in (native, "python"):
            cells = [
                _ratio(None if (x := r[phase].get((engine, path))) is None else x.ratio)
                for phase in ("simulate", "load")
                for r in relative
            ]
            if any(cells):
                lines.append(
                    f"| {overhead.engine_label(engine)} | {overhead.PATH_LABELS[path]} | "
                    + " | ".join(cells)
                    + " |"
                )
    results = tuple(
        benchmark.result_from_measurements(list(run.engine)) if run.engine else None
        for run in (release, develop)
    )
    lines += [
        "",
        "### The engine benchmark relative to sbmlsim-core",
        "",
        "| measure | engine | releases | development heads |",
        "|---|---|---:|---:|",
    ]
    for field, column in benchmark.RATIO_MEASURES:
        found = [
            {} if result is None else benchmark.relative_means(result, field)
            for result in results
        ]
        engines = list(dict.fromkeys(e for f in found for e in f))
        for engine in engines:
            cells = [
                _ratio(None if (x := f.get(engine)) is None else x.value) for f in found
            ]
            lines.append(
                f"| {column} | {benchmark.engine_label(engine)} | {cells[0]} | {cells[1]} |"
            )
    lines += [
        "",
        "- Both runs are the same procedure on the same machine: `scripts/benchmark/run.sh` with `BENCHMARK_ENGINES=release` and `develop`. The development heads are the head of the default branch of sbmlsim-core, of the branch `develop` of roadrunner and of the default branch of AMICI at the time of the run, each built from source with its native path from the same commit (roadrunner and its harness with `-march=x86-64 -ffp-contract=off`, AMICI with `-ffp-contract=off`); COPASI is its release in both.",
        "- Every number is the geometric mean over the models of a ratio of two medians of the same run, as in the tables of the releases above; `Python − native` is the median over the models.",
        "- A pair of the native benchmark enters only when its native path agreed with its Python path bit for bit; an engine whose development head did not build or did not agree has no number in its column.",
    ]
    return "\n".join(lines) + "\n"


def write_page(release: Run, develop: Run, page: Path) -> None:
    """Write the tables into the page of the benchmark, between `START` and `END`.

    Raises:
        ValueError: for a page without the markers.
    """
    text = page.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise ValueError(
            f"{page} has no markers of the development heads ({START!r}, {END!r})."
        )
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    page.write_text(
        f"{head}{START}\n\n{markdown(release, develop)}\n{END}{tail}", encoding="utf-8"
    )
