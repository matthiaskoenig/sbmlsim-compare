"""The releases of the engines and the heads of their development branches, side by side.

The benchmark machine measures the engines on their newest releases (the
run, the headline of the page of the benchmark) and, by hand, on the
heads of their development branches built from source (`engines: develop`
of the workflow `benchmark`, `scripts/benchmark/run.sh`): sbmlsim-core,
libroadrunner, AMICI and libOpenCOR each with their native path from the
same commit, COPASI and sbml2cellml, the converter of OpenCOR, at their
releases. `markdown` puts the two runs next to each other: the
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
from sbmlsim_compare import measurement as m
from sbmlsim_compare.timings import DEFINITIONS_END, DEFINITIONS_START

#: the marker of the start of the tables in the page of the benchmark
START: Final = "<!-- the releases and the development heads, written by `scripts/benchmark/page.py` -->"

#: the marker of their end
END: Final = "<!-- the end of the development heads -->"

#: the marker of the start of the paragraph of the run the page was written from
RUN_START: Final = (
    "<!-- the run of this page, written by `scripts/benchmark/page.py` -->"
)

#: the marker of its end
RUN_END: Final = "<!-- the end of the run of this page -->"

#: the link of the dashboard to the latest runs of the benchmark
DASHBOARD: Final = "dashboard/?run=benchmark"

#: the engines and paths in the order of the tables
ROWS: Final[tuple[tuple[str, str], ...]] = (
    ("core", "python"),
    ("core", "python-jit"),
    ("core", "rust"),
    ("core", "rust-jit"),
    ("roadrunner", "python"),
    ("roadrunner", "cpp"),
    ("copasi", "python"),
    ("amici", "python"),
    ("amici", "cpp"),
    ("opencor", "python"),
    ("opencor", "cpp"),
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

    def window(self) -> tuple[str, str] | None:
        """Get the times of its first and its last measurement, as the dashboard names a run, `None` without one."""
        created = sorted(str(d["created"]) for d in (*self.engine, *self.native))
        return (created[0], created[-1]) if created else None

    def loads(self) -> tuple[float, float] | None:
        """Get the smallest and the largest load of the machine its measurements recorded, `None` without one."""
        found = [
            float(load)
            for d in (*self.engine, *self.native)
            if (load := d["environment"]["machine"].get("load")) is not None
        ]
        return (min(found), max(found)) if found else None

    def versions(self) -> dict[tuple[str, str], str]:
        """Get the version of every engine and path it measured, with the commit of a build from source."""
        found: dict[tuple[str, str], set[str]] = {}
        for document in (*self.engine, *self.native):
            version = document["engine"].get("version")
            if version:
                key = (str(document["engine"]["name"]), m.row_path(document))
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
        "- Both runs are the same procedure on the same machine: `scripts/benchmark/run.sh` with `BENCHMARK_ENGINES=release` and `develop`. The development heads are the head of the default branch of sbmlsim-core, of the branch `develop` of roadrunner and of the default branches of AMICI and of libOpenCOR at the time of the run, each built from source with its native path from the same commit (roadrunner and its harness with `-march=x86-64 -ffp-contract=off`, AMICI with `-ffp-contract=off`); COPASI and sbml2cellml, the converter of OpenCOR, are their releases in both.",
        "- Every number is the geometric mean over the models of a ratio of two medians of the same run, as in the tables of the releases above; `Python − native` is the median over the models.",
        "- A pair of the native benchmark enters only when its native path agreed with its Python path bit for bit; an engine whose development head did not build or did not agree has no number in its column.",
    ]
    return "\n".join(lines) + "\n"


def _utc(time: str) -> str:
    """Get a time of a measurement as the dashboard shows it, e.g. `2026-12-04 09:14`."""
    return time[:16].replace("T", " ")


def run_markdown(
    run: Run,
    conditions: Mapping[str, Any] | None = None,
    engines: Mapping[str, Any] | None = None,
) -> str:
    """Get the paragraph which names the run the tables and figures of the page were written from.

    The run is named as the dashboard names it: by the times of its first and
    its last measurement (`measured` of its `run.json`), and by the id of the
    workflow run where `engines.json` records it (`run`).

    Args:
        run: the measurements of the run of the releases.
        conditions: the conditions of the machine before the measurement,
            `conditions.json` of the run.
        engines: the engines of the run, `engines.json` of the run.

    Returns:
        The paragraph, empty for a run without a measurement.
    """
    window = run.window()
    if window is None:
        return ""
    first, last = window
    day = first[:10]
    span = f"{_utc(first)} to {_utc(last) if last[:10] != day else last[11:16]} UTC"
    workflow = (engines or {}).get("run")
    name = (
        f"run {workflow} of the workflow `benchmark`"
        if workflow
        else "the run of the workflow `benchmark`"
    )
    text = (
        f"The tables and the figures of this page are {name} measured on {span}, "
        f"the run the [dashboard]({DASHBOARD}) lists as measured at the same times"
    )
    cpus = (conditions or {}).get("cpus")
    loads = run.loads()
    start = (conditions or {}).get("load")
    if cpus:
        text += f", pinned to the CPUs {cpus}"
        if conditions and conditions.get("quiet") is True:
            text += " after its wait for a quiet machine"
    if start:
        text += (
            f": the load average of the last minute was {start[0]:g} when the "
            "measurement started (`docs/data/conditions.json`)"
        )
        if loads is not None:
            text += (
                f" and {loads[0]:g} to {loads[1]:g} during its measurements (the "
                "load every measurement records, `environment.machine.load`)"
            )
    text += "."
    versions = (engines or {}).get("versions") or {}
    if versions:
        listed = [f"{name} {entry['version']}" for name, entry in versions.items()]
        text += (
            f" It measured {', '.join(listed[:-1])} and {listed[-1]} "
            "(`docs/data/engines.json`)."
            if len(listed) > 1
            else f" It measured {listed[0]} (`docs/data/engines.json`)."
        )
    return text + "\n"


def absent_markdown() -> str:
    """Get the text of the section of the development heads before a run of them is committed."""
    return (
        "No run of the development heads is committed yet, so this section has no "
        "tables; the [dashboard](dashboard/?run=benchmark-develop&tab=timings&timing=overhead) "
        "shows the latest run of the development heads which was published.\n"
    )


def write_run(text: str, page: Path) -> None:
    """Write the paragraph of the run into the page of the benchmark, between `RUN_START` and `RUN_END`.

    Raises:
        ValueError: for a page without the markers.
    """
    _write_between(page, RUN_START, RUN_END, text, "of the run of this page")


def write_definitions(text: str, page: Path) -> None:
    """Write the table of the phases into the page of the benchmark, between the markers of `timings`.

    Raises:
        ValueError: for a page without the markers.
    """
    _write_between(
        page,
        DEFINITIONS_START,
        DEFINITIONS_END,
        benchmark.wrapped(text),
        "of what the phases measure",
    )


def _write_between(page: Path, start: str, end: str, text: str, what: str) -> None:
    """Write a text into a page between two markers.

    Raises:
        ValueError: for a page without the markers, naming `what`.
    """
    content = page.read_text(encoding="utf-8")
    if start not in content or end not in content:
        raise ValueError(f"{page} has no markers {what} ({start!r}, {end!r}).")
    head, rest = content.split(start, 1)
    _, tail = rest.split(end, 1)
    page.write_text(f"{head}{start}\n\n{text}\n{end}{tail}", encoding="utf-8")


def write_page(release: Run, develop: Run | None, page: Path) -> None:
    """Write the tables into the page of the benchmark, between `START` and `END`.

    Args:
        release: the run of the releases.
        develop: the run of the development heads, `None` before one is
            committed, which writes `absent_markdown`.
        page: the page.

    Raises:
        ValueError: for a page without the markers.
    """
    text = (
        absent_markdown()
        if develop is None
        else benchmark.wrapped(markdown(release, develop))
    )
    _write_between(page, START, END, text, "of the development heads")
