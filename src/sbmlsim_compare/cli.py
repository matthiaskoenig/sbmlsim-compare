r"""The command line of the package: `python -m sbmlsim_compare`.

```bash
# run a corpus on every installed engine into a directory of measurement JSON
python -m sbmlsim_compare run sbml-testsuite --out results
python -m sbmlsim_compare run petab-testsuite --engines core roadrunner --models sbml/0001
python -m sbmlsim_compare run petab-benchmark --smoke --workers 4

# the Python benchmark of the engines on its five models
python -m sbmlsim_compare run benchmark --out results --workers 8

# download corpora into the cache once, which the jobs of a run share
python -m sbmlsim_compare fetch sbml-testsuite biomodels

# the summary of a directory of measurements, and the page of the benchmark
python -m sbmlsim_compare report results [--out summary.md]
python -m sbmlsim_compare report results --native-page docs/benchmarks.md \\
    --native-figure docs/images/benchmarks/native.svg
python -m sbmlsim_compare report results --benchmark-page docs/benchmarks.md \\
    --figure docs/images/benchmarks/engines.svg
python -m sbmlsim_compare report results --wasm-page docs/benchmarks.md

# compare a run with the committed baselines, or write them from it
python -m sbmlsim_compare baseline results --check
python -m sbmlsim_compare baseline results --write

# select the entries of BioModels again (a reviewed diff of the committed list)
python -m sbmlsim_compare select biomodels

# the agreement report of a model package, into docs/agreement/<package>/
python -m sbmlsim_compare agreement pkdb_models results

# the native benchmark: the tasks, the Python path and the equivalence check
# (the Rust and the C++ path are the binaries of native/, see docs/native.md)
python -m sbmlsim_compare native tasks benchmark --out tasks
python -m sbmlsim_compare native python tasks --out results
python -m sbmlsim_compare native check results --tasks tasks

# publish the measurements of a run into the published results of the
# dashboard, the checkout of the branch `results`
python -m sbmlsim_compare publish artifacts/* --out published --run 123456789 \\
    --commit <sha> --run-url <url>
python -m sbmlsim_compare publish artifacts/benchmark artifacts/native --out published \\
    --run 123456789 --kind benchmark --channel develop

# the exact versions and sources of the engines of a run of the benchmark
python -m sbmlsim_compare engines develop --out results/engines.json

# hold the records before the switch to their rules
python -m sbmlsim_compare records check sbmlsim
python -m sbmlsim_compare records check pkdb_models --current current/
python -m sbmlsim_compare records produce sbmlsim --out current/sbmlsim
```

The exit code is 0, 1 for a run whose outcomes differ from the baselines
(`baseline --check`), a record with findings (`records check`) or a native
check which fails (`native check`) and 2 for a bad command line.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

#: the directory of the committed baselines, relative to the working directory
BASELINES = Path("baselines")

#: the name of the Python benchmark as a corpus of the command `run`
BENCHMARK = "benchmark"


def _shard(text: str) -> tuple[int, int]:
    """Get the shard `K/N` of the command line."""
    k, _, n = text.partition("/")
    try:
        shard = (int(k), int(n))
    except ValueError:
        raise argparse.ArgumentTypeError(f"a shard is K/N, not '{text}'") from None
    if not 1 <= shard[0] <= shard[1]:
        raise argparse.ArgumentTypeError(f"the shard {text} is none of {n}")
    return shard


def _parser() -> argparse.ArgumentParser:
    """Get the parser of the command line."""
    from sbmlsim_compare.backends import ENGINES
    from sbmlsim_compare.corpora import CORPORA
    from sbmlsim_compare.plan import SCOPES

    parser = argparse.ArgumentParser(
        prog="python -m sbmlsim_compare",
        description="Compare and benchmark SBML simulators on pinned corpora.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="run a corpus into measurement JSON")
    run.add_argument("corpus", choices=[*CORPORA, BENCHMARK])
    run.add_argument(
        "--engines", nargs="+", choices=ENGINES, help="every installed engine without"
    )
    run.add_argument("--models", nargs="+", help="the ids of the models, all without")
    run.add_argument("--smoke", action="store_true", help="the smoke set of the corpus")
    run.add_argument(
        "--shard",
        type=_shard,
        help="K/N: the K-th of N shards of the models, every N-th from the K-th on",
    )
    run.add_argument(
        "--out",
        type=Path,
        default=Path("results"),
        help="the directory of the measurements",
    )
    run.add_argument(
        "--workers",
        type=int,
        default=1,
        help="processes of a corpus, workers of the parallel scans of the benchmark",
    )
    run.add_argument(
        "--timeout",
        type=float,
        help="the seconds a model of a corpus may take on its engines, no limit by default",
    )
    run.add_argument(
        "--timecourses",
        action="store_true",
        help="record the time course of every simulation in its measurement",
    )

    report = commands.add_parser("report", help="summarize a directory of measurements")
    report.add_argument("measurements", type=Path)
    report.add_argument(
        "--out", type=Path, help="write the summary instead of printing it"
    )
    report.add_argument(
        "--benchmark-page",
        type=Path,
        help="regenerate the tables of the page of the benchmark",
    )
    report.add_argument(
        "--figure",
        type=Path,
        help="the figures of the benchmark, one SVG per model and one of the geometric means",
    )
    report.add_argument(
        "--native-page",
        type=Path,
        help="regenerate the tables of the native paths and the Python bindings of the page of the benchmark",
    )
    report.add_argument(
        "--native-figure",
        type=Path,
        help="the figures of the native paths and the Python bindings, the times and the means",
    )
    report.add_argument(
        "--wasm-page",
        type=Path,
        help="regenerate the tables of sbmlsim-core in WebAssembly against its Python path of the page of the benchmark",
    )
    report.add_argument(
        "--sweep-page",
        type=Path,
        help="regenerate the section of the sweep over the output times of the page of the benchmark",
    )
    report.add_argument(
        "--sweep-figure",
        type=Path,
        help="the figure of the sweep over the output times, one panel per model",
    )

    agreement = commands.add_parser(
        "agreement",
        help="write the agreement report of a model package",
        description="Write the agreement report of a model package.",
    )
    agreement.add_argument("package")
    agreement.add_argument("measurements", type=Path)
    agreement.add_argument(
        "--out", type=Path, help="the directory, docs/agreement/<package> without"
    )
    agreement.add_argument(
        "--testsuite",
        type=Path,
        help="the baseline of the core on the SBML Test Suite, the committed one without",
    )

    baseline = commands.add_parser("baseline", help="check or write the baselines")
    baseline.add_argument("measurements", type=Path)
    baseline.add_argument("--baselines", type=Path, default=BASELINES)
    baseline.add_argument(
        "--engines",
        nargs="+",
        choices=ENGINES,
        help="the engines whose baselines are checked or written, every one without",
    )
    baseline.add_argument(
        "--full",
        action="store_true",
        help="the run measured every model: a model of a baseline it lacks is a difference",
    )
    baseline.add_argument(
        "--any-version",
        action="store_true",
        help="the run is of another version of the corpus: compare the models the baseline has",
    )
    baseline.add_argument(
        "--corpus",
        help="the corpus of a full run, whose baselines an engine without measurements is "
        "compared with; the corpora of the measurements without",
    )
    fetch = commands.add_parser(
        "fetch", help="download corpora into the cache, every model of them"
    )
    fetch.add_argument("corpora", nargs="+", choices=list(CORPORA))
    select = commands.add_parser(
        "select", help="select the entries of a corpus and write their list"
    )
    select.add_argument("corpus", choices=["biomodels"])
    select.add_argument(
        "--out", type=Path, help="the list, the committed one of the package without"
    )
    select.add_argument(
        "--models", nargs="+", help="the entries, every curated one without"
    )
    select.add_argument(
        "--reparse",
        action="store_true",
        help="parse the SED-ML of the usable entries of the list again from the cache, without the API",
    )

    units = commands.add_parser("plan", help="the work units of a run")
    units.add_argument("scope", choices=list(SCOPES))
    units.add_argument(
        "--format",
        choices=("table", "github", "slurm"),
        default="table",
        help="the table for a reader, the matrix of the workflow, the lines of the array",
    )
    units.add_argument(
        "--shards",
        nargs="*",
        default=[],
        metavar="CORPUS:GROUP=N",
        help="the shards of a group, the ones of the plan without",
    )

    publish = commands.add_parser(
        "publish", help="publish the measurements of a run for the dashboard"
    )
    publish.add_argument(
        "measurements",
        type=Path,
        nargs="+",
        help="the directories of the measurements; of one model, engine and path the first is kept",
    )
    publish.add_argument(
        "--out",
        type=Path,
        required=True,
        help="the published results, the checkout of the branch `results`",
    )
    publish.add_argument(
        "--run", required=True, help="the id of the workflow run, e.g. GITHUB_RUN_ID"
    )
    publish.add_argument("--commit", help="the commit of sbmlsim-compare")
    publish.add_argument("--run-url", help="the page of the workflow run")
    publish.add_argument("--trigger", help="what started the run, e.g. schedule")
    publish.add_argument(
        "--timings-note",
        help="what the run says of its timings, e.g. that its machine was loaded",
    )
    publish.add_argument(
        "--require-coverage",
        type=Path,
        help="require every measurement key of this published run before writing",
    )
    publish.add_argument(
        "--kind",
        choices=["corpora", "benchmark"],
        default="corpora",
        help="the kind of the run: the corpora, or the speed benchmarks of the benchmark machine",
    )

    publish.add_argument(
        "--channel",
        choices=["release", "develop"],
        help="the engines of a run of the benchmark: their newest releases (the "
        "default of a run of the benchmark) or the heads of their development branches",
    )

    engines = commands.add_parser(
        "engines",
        help="the exact versions and sources of the engines of this environment",
    )
    engines.add_argument("channel", choices=["release", "develop"])
    engines.add_argument("--out", type=Path, help="write them into this JSON file")

    records = commands.add_parser(
        "records", help="hold the records before the switch to their rules"
    )
    records.add_argument("action", choices=["check", "produce"])
    records.add_argument("package", choices=["sbmlsim", "pkpdsim", "pkdb_models"])
    records.add_argument(
        "--current",
        type=Path,
        help="the current results: a JSON of the documents by record or a directory; "
        "the ones this package computes without",
    )
    records.add_argument("--records", type=Path, help="the directory of the records")
    records.add_argument("--names", nargs="+", help="the records, every one without")
    records.add_argument(
        "--repository", type=Path, help="a checkout of sbmlsim for its toy packages"
    )
    records.add_argument("--out", type=Path, help="the directory of `produce`")
    records.add_argument("--json", type=Path, help="write the findings as JSON")
    action = baseline.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--check", action="store_true", help="exit 1 when an outcome differs"
    )
    action.add_argument(
        "--write", action="store_true", help="write the baselines of the run"
    )
    return parser


def _run(arguments: argparse.Namespace) -> int:
    """Run a corpus or the benchmark."""
    if arguments.corpus == BENCHMARK:
        from sbmlsim_compare import benchmark

        result = benchmark.measure(
            arguments.models or list(benchmark.MODELS),
            [benchmark.Engine(e) for e in (arguments.engines or benchmark.ENGINES)],
            repetitions=benchmark.REPETITIONS,
            rounds=benchmark.ROUNDS,
            warmups=benchmark.WARMUPS,
            points=benchmark.POINTS,
            workers=max(1, arguments.workers),
        )
        from sbmlsim_compare import measurement

        for document in benchmark.measurements(result):
            measurement.write(document, arguments.out)
        print(benchmark.markdown(result))
        return 0

    from sbmlsim_compare import corpora

    def progress(key: str, documents: list[dict]) -> None:
        outcomes = ", ".join(
            f"{d['engine']['name']} {d['status'].get('outcome') or d['status']['code']}"
            for d in documents
        )
        print(f"{key}: {outcomes}", flush=True)

    corpora.run(
        arguments.corpus,
        arguments.out,
        engines=arguments.engines,
        ids=arguments.models,
        smoke=arguments.smoke,
        shard=arguments.shard,
        workers=arguments.workers,
        progress=progress,
        timeout=arguments.timeout,
        timecourses=arguments.timecourses,
    )
    return 0


def _report(arguments: argparse.Namespace) -> int:
    """Summarize measurements, and write the page of the benchmark."""
    from sbmlsim_compare import measurement
    from sbmlsim_compare.report import summary

    documents = list(measurement.read(arguments.measurements))
    text = summary(documents)
    if arguments.out:
        arguments.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    if arguments.benchmark_page or arguments.figure:
        from sbmlsim_compare import benchmark

        result = benchmark.result_from_measurements(documents)
        if arguments.benchmark_page:
            benchmark.write_page(result, arguments.benchmark_page)
        if arguments.figure:
            benchmark.figure(result, arguments.figure)
    if arguments.native_page or arguments.native_figure:
        from sbmlsim_compare import overhead

        found = overhead.pairs(documents)
        if arguments.native_page:
            overhead.write_page(
                found, arguments.native_page, overhead.jit_pairs(documents)
            )
        if arguments.native_figure:
            overhead.figures(found, arguments.native_figure)
    if arguments.wasm_page:
        from sbmlsim_compare import webassembly

        webassembly.write_page(webassembly.models(documents), arguments.wasm_page)
    if arguments.sweep_page or arguments.sweep_figure:
        from sbmlsim_compare import sweep as sweep_report

        points = sweep_report.points_of(documents)
        if arguments.sweep_figure:
            sweep_report.figure(points, arguments.sweep_figure)
        if arguments.sweep_page:
            figure_path = (
                "images/benchmarks/sweep.svg"
                if arguments.sweep_figure is None
                else f"images/benchmarks/{arguments.sweep_figure.name}"
            )
            sweep_report.write_page(points, arguments.sweep_page, figure_path)
    return 0


def _baseline(arguments: argparse.Namespace) -> int:
    """Check a run against the baselines or write them."""
    from sbmlsim_compare import baselines, measurement

    documents = [
        d
        for d in measurement.read(arguments.measurements)
        if d["corpus"]["name"] != BENCHMARK
        and (not arguments.engines or d["engine"]["name"] in arguments.engines)
    ]
    if arguments.write:
        for path in baselines.write(documents, arguments.baselines):
            print(path)
        return 0
    differences = baselines.differences(
        [
            d
            for d in documents
            if not arguments.corpus or d["corpus"]["name"] == arguments.corpus
        ],
        arguments.baselines,
        arguments.full,
        arguments.any_version,
        corpus=arguments.corpus,
        engines=arguments.engines,
    )
    for line in differences:
        print(line)
    return 1 if differences else 0


def _fetch(arguments: argparse.Namespace) -> int:
    """Download corpora into the cache."""
    from sbmlsim_compare import corpora

    for name in arguments.corpora:
        print(corpora.fetch(name))
    return 0


def _select(arguments: argparse.Namespace) -> int:
    """Select the entries of BioModels and write their list."""
    from sbmlsim_compare.corpora import biomodels

    out = arguments.out or biomodels.selection_path()
    if arguments.reparse:
        import shutil

        listing = biomodels.read_selection()
        root = biomodels.fetch(listing)
        list(biomodels.entries(root, None, listing))  # every usable entry is there
        content = biomodels.reparse(listing, root)
        biomodels.write_selection(content, out)
        target = root.with_name(str(content["version"]))
        if root != target and not target.exists() and root.is_dir():
            # the files of the entries are the pinned ones of either list
            shutil.copytree(root, target)
        print(f"{out}: {content['counts']}, version {content['version']}")
        return 0

    def progress(line: dict) -> None:
        print(
            f"{line['id']}: {line['status']} {line['reason'] or ''}".rstrip(),
            flush=True,
        )

    content = biomodels.select(out, ids=arguments.models, progress=progress)
    print(f"{out}: {content['counts']}, version {content['version']}")
    return 0


def _publish(arguments: argparse.Namespace) -> int:
    """Publish the measurements of a run for the dashboard."""
    from sbmlsim_compare import publish

    published = publish.publish(
        arguments.measurements,
        arguments.out,
        arguments.run,
        commit=arguments.commit,
        run_url=arguments.run_url,
        trigger=arguments.trigger,
        timings_note=arguments.timings_note,
        require_coverage=arguments.require_coverage,
        kind=arguments.kind,
        channel=arguments.channel,
    )
    run = published.run
    print(f"{published.directory}: {publish.size_text(run['bytes'])}")
    for dataset in run["datasets"]:
        print(
            f"  {dataset['id']}: {dataset['models']} models, "
            f"{dataset['measurements']} measurements, "
            f"{publish.size_text(dataset['bytes'])}"
        )
    if run["duplicates"]:
        print(f"  {run['duplicates']} measurements of a model measured before skipped")
    for line in run["unreadable"]:
        print(f"  unreadable: {line}")
    return 0


def _plan(arguments: argparse.Namespace) -> int:
    """Print the work units of a run.

    Args:
        arguments: the arguments of the command line.

    Returns:
        The exit code, 2 for a scope or a shard which is not valid.
    """
    from sbmlsim_compare import plan as planning

    try:
        units = planning.plan(
            arguments.scope, shards=planning.parse_shards(arguments.shards) or None
        )
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    if arguments.format == "github":
        print(json.dumps(planning.github_matrix(units)))
        return 0
    if arguments.format == "slurm":
        print("\n".join(planning.slurm_lines(units)))
        return 0
    rows = [("unit", "corpus", "engines", "shard", "hours", "cpus", "memory")] + [
        (
            unit.key,
            unit.corpus,
            " ".join(unit.engines),
            unit.shard or "",
            f"{unit.hours} h",
            str(unit.cpus),
            f"{unit.memory_gb} G",
        )
        for unit in units
    ]
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        print(
            "  ".join(
                cell.ljust(width) for cell, width in zip(row, widths, strict=True)
            ).rstrip()
        )
    return 0


def _engines(arguments: argparse.Namespace) -> int:
    """Write the exact versions and sources of the engines of this environment."""
    import json

    from sbmlsim_compare import measurement

    text = json.dumps(measurement.engines_record(arguments.channel), indent=1) + "\n"
    if arguments.out:
        arguments.out.parent.mkdir(parents=True, exist_ok=True)
        arguments.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


def _records(arguments: argparse.Namespace) -> int:
    """Hold the records of a package to their rules, or compute their current results."""
    import json

    from sbmlsim_compare import records
    from sbmlsim_compare.records import produce

    manifest = records.Manifest.read(
        arguments.package, arguments.records or records.RECORDS
    )
    if arguments.action == "produce" or arguments.current is None:
        current = produce.produce(manifest, arguments.names, arguments.repository)
        if arguments.out:
            for name, document in current.items():
                path = arguments.out / name.removesuffix(".gz")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(document) + "\n", encoding="utf-8")
                print(path)
        if arguments.action == "produce":
            return 0
    else:
        current = records.read_current(arguments.current, manifest)
        if arguments.names:
            current = {k: v for k, v in current.items() if k in arguments.names}
    findings = records.evaluate(manifest, current)
    for name in current:
        count = sum(1 for f in findings if f.record == name)
        print(f"{manifest.package} {name}: {count} findings")
    for finding in findings:
        print(finding)
    if arguments.json:
        arguments.json.write_text(
            json.dumps([f.to_dict() for f in findings], indent=1) + "\n",
            encoding="utf-8",
        )
    return 1 if findings else 0


def _agreement(arguments: argparse.Namespace) -> int:
    """Write the agreement report of a package."""
    from sbmlsim_compare import agreement, measurement

    data = agreement.report(
        measurement.read(arguments.measurements),
        arguments.package,
        arguments.testsuite or agreement.TESTSUITE_BASELINE,
    )
    out = arguments.out or agreement.DOCS_DIRECTORY / arguments.package
    for path in agreement.write(data, out):
        print(path)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: the arguments, the ones of the process without.

    Returns:
        The exit code.
    """
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(
        level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s"
    )
    if argv[:1] == ["native"]:
        from sbmlsim_compare.native import cli as native_cli

        return native_cli.main(argv[1:])
    arguments = _parser().parse_args(argv)
    if arguments.command == "run":
        return _run(arguments)
    if arguments.command == "report":
        return _report(arguments)
    if arguments.command == "agreement":
        return _agreement(arguments)
    if arguments.command == "select":
        return _select(arguments)
    if arguments.command == "fetch":
        return _fetch(arguments)
    if arguments.command == "records":
        return _records(arguments)
    if arguments.command == "publish":
        return _publish(arguments)
    if arguments.command == "engines":
        return _engines(arguments)
    if arguments.command == "plan":
        return _plan(arguments)
    return _baseline(arguments)


if __name__ == "__main__":
    sys.exit(main())
