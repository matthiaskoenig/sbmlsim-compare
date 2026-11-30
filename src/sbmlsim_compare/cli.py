r"""The command line of the package: `python -m sbmlsim_compare`.

```bash
# run a corpus on every installed engine into a directory of measurement JSON
python -m sbmlsim_compare run sbml-testsuite --out results
python -m sbmlsim_compare run petab-testsuite --engines core roadrunner --models sbml/0001
python -m sbmlsim_compare run petab-benchmark --smoke --workers 4

# the Python benchmark of the engines on its five models
python -m sbmlsim_compare run benchmark --out results --workers 8

# the summary of a directory of measurements, and the page of the benchmark
python -m sbmlsim_compare report results [--out summary.md]
python -m sbmlsim_compare report results --benchmark-page docs/benchmarks.md \\
    --figure docs/images/benchmarks/engines.svg

# compare a run with the committed baselines, or write them from it
python -m sbmlsim_compare baseline results --check
python -m sbmlsim_compare baseline results --write
```

The exit code is 0, 1 for a run whose outcomes differ from the baselines
(`baseline --check`) and 2 for a bad command line.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

#: the directory of the committed baselines, relative to the working directory
BASELINES = Path("baselines")

#: the name of the Python benchmark as a corpus of the command `run`
BENCHMARK = "benchmark"


def _parser() -> argparse.ArgumentParser:
    """Get the parser of the command line."""
    from sbmlsim_compare.backends import ENGINES
    from sbmlsim_compare.corpora import CORPORA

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
        "--figure", type=Path, help="the figures of the benchmark, one SVG per model"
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
        workers=arguments.workers,
        progress=progress,
        timeout=arguments.timeout,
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
    differences = baselines.differences(documents, arguments.baselines, arguments.full)
    for line in differences:
        print(line)
    return 1 if differences else 0


def main(argv: list[str] | None = None) -> int:
    """Run the command line.

    Args:
        argv: the arguments, the ones of the process without.

    Returns:
        The exit code.
    """
    arguments = _parser().parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s"
    )
    if arguments.command == "run":
        return _run(arguments)
    if arguments.command == "report":
        return _report(arguments)
    return _baseline(arguments)


if __name__ == "__main__":
    sys.exit(main())
