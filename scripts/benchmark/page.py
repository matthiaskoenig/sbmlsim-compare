"""The page of the benchmark from a run of the benchmark machine: the committed data, its tables and figures.

    uv run --no-sync python scripts/benchmark/page.py OUT
    uv run --no-sync python scripts/benchmark/page.py --develop DEVELOP
    uv run --no-sync python scripts/benchmark/page.py OUT --develop DEVELOP

OUT is the directory of `scripts/benchmark/run.sh` (or of an artifact `measurements-benchmark` of
the workflow `benchmark`) of a run on the releases of the engines, DEVELOP the one of a run on the
heads of their development branches (`BENCHMARK_ENGINES=develop`, `engines: develop` of the
workflow). The measurements of the engine benchmark of OUT replace `docs/data/benchmarks`, the ones
of its native benchmark replace `docs/data/native` without the outputs of their simulations (the
equivalence check compared them and wrote its agreements into the measurements; the page reads
the timings and the agreements), and DEVELOP replaces `docs/data/develop/benchmarks` and
`docs/data/develop/native` alike. The tables and figures of `docs/benchmarks.md`, the paragraph
which names the run and its versions, what the native tables say and the table of what the phases
measure, the tables of sbmlsim-core in WebAssembly and the stack of the run are written again from
the committed data, so the page is always the one of its data: the releases are its headline,
and the development heads are a section of their own beside them (`sbmlsim_compare.heads`) once
they are committed. The conditions of the machine before the measurement are `conditions.json`
and the engines of the run `engines.json` of each directory of data.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from sbmlsim_compare import benchmark, heads, overhead, stack, sweep, webassembly
from sbmlsim_compare import measurement as m
from sbmlsim_compare import timings as tp

#: the root of the repository
ROOT = Path(__file__).resolve().parents[2]

#: the committed measurements of the engine benchmark and of the native benchmark
BENCHMARKS = ROOT / "docs" / "data" / "benchmarks"
NATIVE = ROOT / "docs" / "data" / "native"

#: the committed data of the run on the heads of the development branches of the engines
DEVELOP = ROOT / "docs" / "data" / "develop"

#: the files of a run beside its measurements which are committed with them
RECORDS = ("conditions.json", "engines.json")

#: the page and its figures
PAGE = ROOT / "docs" / "benchmarks.md"
FIGURES = ROOT / "docs" / "images" / "benchmarks"


def commit_data(out: Path, data: Path = ROOT / "docs" / "data") -> tuple[int, int]:
    """Copy the measurements of a run into committed data; the numbers of measurements copied.

    Args:
        out: the directory of the run.
        data: the directory of the data, `docs/data` of the releases or
            `docs/data/develop` of the development heads.
    """
    engine = list(m.read(out / "benchmark"))
    native = [d for d in m.read(out / "native") if "task" in d]
    if not engine or not native:
        raise SystemExit(
            f"{out} has no measurements of the engine benchmark or of the native benchmark"
        )
    benchmarks, natives = data / "benchmarks", data / "native"
    for directory in (benchmarks, natives):
        shutil.rmtree(directory, ignore_errors=True)
    for document in engine:
        m.write(document, benchmarks)
    for document in native:
        document.pop("outputs", None)
        m.write(document, natives)
    for name in RECORDS:
        record = out / name
        if record.is_file():
            found = json.loads(record.read_text(encoding="utf-8"))
            (data / name).write_text(
                json.dumps(found, indent=1) + "\n", encoding="utf-8"
            )
    return len(engine), len(native)


def write_page() -> None:
    """Write the tables, the figures and the paragraphs of numbers of the page from the committed data."""
    release = _run(ROOT / "docs" / "data")
    result = benchmark.result_from_measurements(list(release.engine))
    benchmark.write_page(result, PAGE)
    benchmark.figure(result, FIGURES / "engines.svg")
    found = overhead.pairs(release.native)
    overhead.write_page(found, PAGE, overhead.jit_pairs(release.native))
    overhead.figures(found, FIGURES / "native.svg")
    # the sweep over the output times, the engine benchmark at every count
    points = sweep.points_of(release.engine)
    if points:
        sweep.figure(points, FIGURES / "sweep.svg")
    sweep.write_page(points, PAGE, "images/benchmarks/sweep.svg")
    webassembly.write_page(webassembly.models(release.native), PAGE)
    conditions = _record(ROOT / "docs" / "data", "conditions.json")
    stack.write_page(stack.stack((*release.engine, *release.native), conditions), PAGE)
    heads.write_run(
        heads.run_markdown(
            release,
            conditions,
            _record(ROOT / "docs" / "data", "engines.json"),
        ),
        PAGE,
    )
    measured = tp.measured_timings((*release.engine, *release.native))
    heads.write_definitions(
        tp.definitions_markdown(tp.phase_definitions("warm", measured)), PAGE
    )
    develop = _run(DEVELOP) if (DEVELOP / "native").is_dir() else None
    heads.write_page(release, develop, PAGE)


def _record(data: Path, name: str) -> dict | None:
    """Get a committed record of a run beside its measurements, `None` without it."""
    path = data / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _run(data: Path) -> heads.Run:
    """Get the committed measurements of a run."""
    return heads.Run(
        engine=list(m.read(data / "benchmarks")), native=list(m.read(data / "native"))
    )


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "out",
        type=Path,
        nargs="?",
        help="a run on the releases of the engines; the committed data again without",
    )
    parser.add_argument(
        "--develop",
        type=Path,
        help="a run on the heads of the development branches of the engines",
    )
    arguments = parser.parse_args()
    for out, data, what in (
        (arguments.out, ROOT / "docs" / "data", "releases"),
        (arguments.develop, DEVELOP, "development heads"),
    ):
        if out is not None:
            engine, native = commit_data(out, data)
            print(
                f"{what}: {engine} measurements of the engine benchmark, {native} of the native benchmark"
            )
    write_page()
    print(f"wrote {PAGE.relative_to(ROOT)} and its figures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
