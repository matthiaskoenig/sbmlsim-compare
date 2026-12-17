"""The agreement report of a model package: its models on every engine, compared with the engine core.

The code verification a release of a model cites: per model, variant,
simulation and engine the status and the agreement with the engine core (the
scaled measure of the benchmark, `measurement.scaled_agreement`, its mixed
criterion: the largest difference of every column at most 2.7e-7 of its
largest magnitude in the core plus the absolute tolerance of the run; the
measurements of the criterion before it, max_rel <= 2.7e-7 and max_abs <=
the absolute tolerance, are reported by theirs), with the result of the engine core on the SBML Test Suite and the
versions of the engines, of sbmlsim and of the corpus.

The measurements of a package are the ones tagged `package:<name>` (the
complex models: `pkdb_models` the variants of pkdb_models, `sbmlsim` the
models of the benchmark). `python -m sbmlsim_compare agreement
<package> <measurements>` writes, at stable paths of the documentation site,

- `docs/agreement/<package>/index.md`, the page
  (`https://matthiaskoenig.github.io/sbmlsim-compare/agreement/<package>/`),
- `docs/agreement/<package>/agreement.json`, its data (`AGREEMENT_SCHEMA`,
  `.../agreement/<package>/agreement.json`),
- `docs/agreement/<package>/agreement.svg`, the figure: the largest
  difference of a column over its bound of every simulation per engine (the
  largest relative difference under the criterion before it), drawn by the
  renderer of sbmlsim-core.

The engines are grouped by the path they were driven through (`python`, and
the native paths `rust` and `cpp` of `sbmlsim_compare.native`): a column of
the report is an engine on a path (`column_of`), the engine alone for the
Python path, e.g. `roadrunner`, and the engine with its path otherwise, e.g.
`core (rust)` or `roadrunner (cpp)`.
"""

from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final

from sbmlsim_compare.backends import ENGINES
from sbmlsim_compare.baselines import outcome
from sbmlsim_compare.measurement import AGREEMENT_RTOL, MIXED, path_order, row_path
from sbmlsim_compare.palette import engine_colour, engine_name, engine_path_name

#: the version of the format of the data of a report
AGREEMENT_SCHEMA: Final = "agreement/1"

#: the site of the documentation
SITE: Final = "https://matthiaskoenig.github.io/sbmlsim-compare"

#: the directory of the reports in the documentation
DOCS_DIRECTORY: Final = Path("docs") / "agreement"

#: the baseline of the engine core on the SBML Test Suite
TESTSUITE_BASELINE: Final = Path("baselines") / "sbml-testsuite" / "core.json"


#: the smallest difference drawn on the logarithmic axis, an exact agreement
FLOOR: Final = 1e-17


def column_of(engine: str, path: str) -> str:
    """Get the column of an engine on a path: the engine alone for the Python path."""
    return engine if path == "python" else f"{engine} ({path})"


def _path_of(document: Mapping[str, Any]) -> str:
    """Get the row of a measurement (`measurement.row_path`), `python` for one without a path."""
    return row_path(document) if "path" in document else "python"


def _columns(documents: Iterable[Mapping[str, Any]]) -> list[tuple[str, str, str]]:
    """Get the columns of measurements as (column, engine, path), engines first, then paths."""
    present = {(d["engine"]["name"], _path_of(d)) for d in documents}
    return [
        (column_of(engine, path), engine, path)
        for engine in ENGINES
        for path in sorted({p for e, p in present if e == engine}, key=path_order)
    ]


def tags_of(document: Mapping[str, Any]) -> dict[str, str]:
    """Get the tags `name:value` of the model of a measurement as a mapping."""
    found = {}
    for tag in document["model"].get("tags", []):
        name, _, value = str(tag).partition(":")
        if value:
            found[name] = value
    return found


def package_documents(
    documents: Iterable[Mapping[str, Any]], package: str
) -> list[Mapping[str, Any]]:
    """Get the measurements of a package, the ones tagged `package:<name>`."""
    return [d for d in documents if tags_of(d).get("package") == package]


def _testsuite(baseline: Path) -> dict[str, Any] | None:
    """Get the result of the engine core on the SBML Test Suite from its baseline."""
    if not Path(baseline).is_file():
        return None
    content = json.loads(Path(baseline).read_text(encoding="utf-8"))
    return {
        "version": content.get("version"),
        "engine": content.get("engine"),
        "engine_versions": content.get("engine_versions"),
        "cases": content.get("n_models"),
        "passed": content.get("n_passed"),
        "outcomes": dict(Counter(content.get("outcomes", {}).values())),
    }


def _versions(documents: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    """Get the versions of the engines on their paths and of the packages the measurements name."""
    versions: dict[str, set[str]] = defaultdict(set)
    for document in documents:
        column = column_of(document["engine"]["name"], _path_of(document))
        versions[column].add(str(document["engine"]["version"]))
        environment = document.get("environment", {})
        packages = environment.get("packages", {})
        sources = environment.get("sources", {}) or {}
        for name in ("sbmlsim", "sbmlsim-core", "sbmlsim-compare"):
            if packages.get(name):
                commit = (sources.get(name) or {}).get("commit")
                suffix = f" (git {str(commit)[:8]})" if commit else ""
                versions[name].add(f"{packages[name]}{suffix}")
    return {name: sorted(values) for name, values in sorted(versions.items())}


def criterion_kind(documents: Iterable[Mapping[str, Any]]) -> str:
    """Get the criterion of the agreements of the measurements with the core.

    The kind of the first agreement with the core which names one, the mixed
    criterion without any: the measurements of one run share their criterion.
    """
    for document in documents:
        kind = ((document["agreement"].get("core") or {}).get("criterion") or {}).get(
            "kind"
        )
        if kind:
            return str(kind)
    return MIXED


def report(
    documents: Iterable[Mapping[str, Any]],
    package: str,
    testsuite: Path = TESTSUITE_BASELINE,
) -> dict[str, Any]:
    """Get the data of the agreement report of a package, see `AGREEMENT_SCHEMA`.

    Args:
        documents: the measurements, every one of the package is used.
        package: the package.
        testsuite: the baseline of the engine core on the SBML Test Suite.

    Returns:
        The report: the corpus, the criterion, the versions, the result of the
        core on the SBML Test Suite, the counts per engine and per model,
        variant and simulation the status and the agreement of every engine.

    Raises:
        ValueError: for a package without measurements.
    """
    chosen = package_documents(documents, package)
    if not chosen:
        raise ValueError(f"No measurements of the package '{package}'.")
    columns = _columns(chosen)
    runs: dict[str, dict[str, Any]] = {}
    counts: dict[str, Counter[str]] = {column: Counter() for column, _, _ in columns}
    for document in sorted(chosen, key=lambda d: str(d["model"]["id"])):
        tags = tags_of(document)
        run = runs.setdefault(
            str(document["model"]["id"]),
            {
                "id": document["model"]["id"],
                "project": tags.get("project"),
                "variant": tags.get("variant"),
                "panel": tags.get("panel"),
                "file": document["model"]["source"],
                "sha256": document["model"]["sha256"],
                "engines": {},
            },
        )
        column = column_of(document["engine"]["name"], _path_of(document))
        against = document["agreement"].get("core") or {}
        run["engines"][column] = {
            "code": document["status"]["code"],
            "outcome": outcome(document),
            "message": document["status"].get("message"),
            "max_rel": against.get("max_rel"),
            "max_abs": against.get("max_abs"),
            "ratio": against.get("ratio"),
            "passed": against.get("passed"),
        }
        counts[column][outcome(document)] += 1
    first = chosen[0]
    absolute = first["simulation"].get("tolerances", {}).get("absolute")
    return {
        "schema": AGREEMENT_SCHEMA,
        "package": package,
        "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "url": f"{SITE}/agreement/{package}/",
        "corpus": {
            "name": first["corpus"]["name"],
            "versions": sorted({d["corpus"]["version"] for d in chosen}),
            # the models of the benchmark do not depend on the version of the
            # corpus, which is the hash of the committed models of pkdb_models
            "benchmark": all(
                str(d["model"]["id"]).startswith("benchmark/") for d in chosen
            ),
        },
        "criterion": {
            "kind": criterion_kind(chosen),
            "relative": AGREEMENT_RTOL,
            "absolute": absolute,
            "tolerances": first["simulation"].get("tolerances"),
        },
        "versions": _versions(chosen),
        "testsuite": _testsuite(testsuite),
        "engines": {
            column: {
                "engine": engine,
                "path": path,
                "simulations": sum(counts[column].values()),
                "outcomes": dict(sorted(counts[column].items())),
            }
            for column, engine, path in columns
        },
        "simulations": list(runs.values()),
    }


def _number(value: float | None) -> str:
    """Get a number of a table, `-` without one."""
    return "-" if value is None else f"{value:.2g}"


def _measure(entry: Mapping[str, Any], kind: str) -> float | None:
    """Get the number of the criterion of an agreement: the ratio to the bound, or the relative difference before it."""
    value = entry.get("ratio") if kind == MIXED else entry.get("max_rel")
    return None if value is None else float(value)


def _cell(entry: Mapping[str, Any] | None, column: str, kind: str) -> str:
    """Get the cell of an engine of a simulation: its outcome and its difference to the core."""
    if entry is None:
        return "-"
    value = _measure(entry, kind)
    if column == "core" or value is None:
        return str(entry["outcome"])
    return f"{entry['outcome']} {_number(value)}"


#: the words of the number of an agreement: under the mixed criterion, and before it
_MEASURES: Final = {
    True: "largest difference of a column over its bound",
    False: "largest relative difference",
}


def _criterion_sentence(criterion: Mapping[str, Any]) -> str:
    """Get the sentence of a page which states the criterion of its agreements."""
    tolerances = criterion["tolerances"]["relative"]
    if criterion.get("kind") == MIXED:
        return f"A simulation agrees with the core when the largest difference of every column is at most {criterion['relative']:g} of the largest magnitude of that column in the core plus {criterion['absolute']:g}, the absolute tolerance of the runs (relative tolerance {tolerances:g}): a column whose magnitude is near the absolute tolerance, e.g. the flux of a fast reaction near its equilibrium, is judged by the accuracy the engines integrate it with. The number of a simulation is its largest difference of a column over that bound, at most 1 where it agrees."
    return f"A simulation agrees with the core when the largest difference of a column relative to the largest magnitude of that column in the core is at most {criterion['relative']:g} and the largest difference of a column which is zero in the core is at most {criterion['absolute']:g}, the absolute tolerance of the runs (relative tolerance {tolerances:g})."


def markdown(data: Mapping[str, Any]) -> str:
    """Get the page of a report in markdown."""
    package = data["package"]
    engines = list(data["engines"])
    criterion = data["criterion"]
    measure = _MEASURES[criterion.get("kind") == MIXED]
    corpus = data["corpus"]
    if corpus.get("benchmark"):
        source = f"Corpus `{corpus['name']}`, its models of the benchmark (the packaged models of sbmlsim and the liver of a machine perfusion of this repository, by their SHA-256 in the data), which do not depend on the committed models of pkdb_models the corpus is versioned by"
    else:
        source = f"Corpus `{corpus['name']}` at {', '.join(corpus['versions'])}"
    lines = [
        f"# Agreement of the models of {package}",
        "",
        f"The models of the package `{package}` simulated by every engine and compared with the engine core (sbmlsim-core), the code verification a release of a model cites. {source}; the data of this page is [agreement.json](agreement.json), generated by `python -m sbmlsim_compare agreement {package} <measurements>` on {data['created']}.",
        "",
        f"{_criterion_sentence(criterion)} The outcome of a simulation: `pass` (the core simulates it, another engine agrees with it), `differs` (another engine simulates it beyond the criterion), `no_reference` (the core does not simulate it), `not_read` and `simulation_error` (the engine does not load the model or does not simulate it), `time_limit` (the run of the model did not end in time). An engine driven through a native path of the native benchmark is a column of its own, e.g. `core (rust)` or `roadrunner (cpp)`.",
        "",
        "## Summary",
        "",
        "| engine | path | version | simulations | outcomes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for column in engines:
        entry = data["engines"][column]
        engine, path = entry.get("engine", column), entry.get("path", "python")
        version = ", ".join(data["versions"].get(column, []))
        outcomes = ", ".join(f"{k} {v}" for k, v in entry["outcomes"].items())
        lines.append(
            f"| {engine_name(engine)} | {path} | {version} | {entry['simulations']} | {outcomes} |"
        )
    suite = data.get("testsuite")
    lines += ["", "## The engine core on the SBML Test Suite", ""]
    if suite:
        measured = ", ".join(suite.get("engine_versions") or [])
        recorded = (
            f"the baseline of this repository, measured with sbmlsim-core {measured}"
            if measured
            else "the baseline of this repository, which records no version of the core"
        )
        lines.append(
            f"The engine core passes {suite['passed']} of the {suite['cases']} semantic cases of the SBML Test Suite at its commit {suite['version']} ({recorded}): "
            + ", ".join(f"{k} {v}" for k, v in sorted(suite["outcomes"].items()))
            + "."
        )
    else:
        lines.append("No baseline of the engine core on the SBML Test Suite.")
    lines += [
        "",
        "## Versions",
        "",
        "| package | versions |",
        "| --- | --- |",
        *(
            f"| {engine_path_name(k)} | {', '.join(v)} |"
            for k, v in data["versions"].items()
        ),
        "",
        "## Simulations",
        "",
        f"The {measure} of every simulation to the engine core, per engine.",
        "",
        f"![The {measure} of every simulation](agreement.svg)",
        "",
        f"The outcome of every engine with its {measure}.",
        "",
        "| project | variant | simulation | "
        + " | ".join(map(engine_path_name, engines))
        + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in engines) + " |",
    ]
    for run in data["simulations"]:
        cells = " | ".join(
            _cell(run["engines"].get(e), e, criterion.get("kind", MIXED))
            for e in engines
        )
        lines.append(
            f"| {run.get('project') or '-'} | {run.get('variant') or '-'} | {run.get('panel') or run['id']} | {cells} |"
        )
    messages = [
        (run["id"], engine, entry["message"])
        for run in data["simulations"]
        for engine, entry in run["engines"].items()
        if entry.get("message")
    ]
    if messages:
        lines += [
            "",
            "## Messages",
            "",
            "| simulation | engine | message |",
            "| --- | --- | --- |",
        ]
        lines += [
            f"| {rid} | {engine_path_name(engine)} | {str(message).replace('|', '/')} |"
            for rid, engine, message in messages
        ]
    return "\n".join(lines) + "\n"


def figure(data: Mapping[str, Any]) -> Any:
    """Draw the agreement with the core of every simulation per engine.

    Under the mixed criterion the largest difference of a column over its
    bound, whose criterion is 1; under the criterion before it the largest
    relative difference, whose criterion is 2.7e-7.

    Returns:
        The chart of sbmlsim-core's renderer, a dot per simulation on a
        logarithmic axis over every difference and the criterion (a dashed
        line), a row per engine which is compared with the core; an exact
        agreement is drawn at `FLOOR`.
    """
    from sbmlsim.plot.chart import Chart, ChartAxis

    engines = [e for e in data["engines"] if e != "core"]
    colours = {
        column: engine_colour(entry.get("engine", column))
        for column, entry in data["engines"].items()
    }
    kind = data["criterion"].get("kind", MIXED)
    threshold = 1.0 if kind == MIXED else AGREEMENT_RTOL
    measure = _MEASURES[kind == MIXED]
    values = {
        engine: [
            max(value, FLOOR)
            for run in data["simulations"]
            if (entry := run["engines"].get(engine))
            and (value := _measure(entry, kind)) is not None
        ]
        for engine in engines
    }
    every = [v for found in values.values() for v in found] or [threshold]
    # the renderer shows a few decades below the largest value by default:
    # every difference and the criterion are on the axis
    low = min(min(every), threshold) / 3.0
    high = max(max(every), threshold) * 3.0
    chart = Chart(
        width=720,
        height=140 + 40 * max(1, len(engines)),
        title=f"{data['package']}: the {measure} to sbmlsim-core",
    )
    plot = chart.plot(
        0,
        0,
        x=ChartAxis(
            label=f"{measure} to sbmlsim-core, logarithmic",
            scale="log",
            grid=True,
            min=low,
            max=high,
            max_decades=40.0,
        ),
        y=ChartAxis(
            scale="category",
            categories=[engine_path_name(e) for e in engines],
            reverse=True,
            label_visible=False,
        ),
        legend=False,
    )
    for engine in engines:
        if values[engine]:
            plot.curve(
                values[engine],
                [engine_path_name(engine)] * len(values[engine]),
                line="none",
                marker="circle",
                size=5,
                color=colours[engine],
                opacity=0.6,
            )
    if engines:
        plot.curve(
            [threshold, threshold],
            [engine_path_name(engines[0]), engine_path_name(engines[-1])],
            line="dashed",
            color="#777777",
        )
    return chart


def write(data: Mapping[str, Any], directory: Path) -> list[Path]:
    """Write a report into its directory: the page, its data and its figure.

    Returns:
        The files written.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    page = directory / "index.md"
    page.write_text(markdown(data), encoding="utf-8")
    content = directory / "agreement.json"
    content.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    written = [page, content]
    if any(e != "core" for e in data["engines"]):
        svg = directory / "agreement.svg"
        figure(data).save(svg)
        written.append(svg)
    return written
