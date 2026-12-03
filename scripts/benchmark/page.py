"""The page of the benchmark from a run of the benchmark machine: the committed data, its tables and figures.

    uv run --no-sync python scripts/benchmark/page.py OUT

OUT is the directory of `scripts/benchmark/run.sh` (or of an artifact `measurements-benchmark` of
the workflow `benchmark`). The measurements of the engine benchmark replace `docs/data/benchmarks`,
the ones of the native benchmark replace `docs/data/native` without the outputs of their
simulations (the equivalence check compared them and wrote its agreements into the measurements;
the page reads the timings and the agreements), and the tables and figures of `docs/benchmarks.md`
are written again from the committed data, so the page is always the one of its data. The
conditions of the machine before the measurement are `docs/data/conditions.json`.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from sbmlsim_compare import benchmark, overhead
from sbmlsim_compare import measurement as m

#: the root of the repository
ROOT = Path(__file__).resolve().parents[2]

#: the committed measurements of the engine benchmark and of the native benchmark
BENCHMARKS = ROOT / "docs" / "data" / "benchmarks"
NATIVE = ROOT / "docs" / "data" / "native"

#: the conditions of the machine the run measured with (`python -m sbmlsim_compare.machine`)
CONDITIONS = ROOT / "docs" / "data" / "conditions.json"

#: the page and its figures
PAGE = ROOT / "docs" / "benchmarks.md"
FIGURES = ROOT / "docs" / "images" / "benchmarks"


def commit_data(out: Path) -> tuple[int, int]:
    """Copy the measurements of a run into the committed data; the numbers of measurements copied."""
    engine = list(m.read(out / "benchmark"))
    native = [d for d in m.read(out / "native") if "task" in d]
    if not engine or not native:
        raise SystemExit(
            f"{out} has no measurements of the engine benchmark or of the native benchmark"
        )
    for directory in (BENCHMARKS, NATIVE):
        shutil.rmtree(directory, ignore_errors=True)
    for document in engine:
        m.write(document, BENCHMARKS)
    for document in native:
        document.pop("outputs", None)
        m.write(document, NATIVE)
    conditions = out / "conditions.json"
    if conditions.is_file():
        found = json.loads(conditions.read_text(encoding="utf-8"))
        CONDITIONS.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8")
    return len(engine), len(native)


def write_page() -> None:
    """Write the tables and the figures of the page from the committed data."""
    result = benchmark.result_from_measurements(list(m.read(BENCHMARKS)))
    benchmark.write_page(result, PAGE)
    benchmark.figure(result, FIGURES / "engines.svg")
    found = overhead.pairs(m.read(NATIVE))
    overhead.write_page(found, PAGE)
    overhead.figures(found, FIGURES / "native.svg")


def main() -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "out", type=Path, nargs="?", help="a run; the committed data again without"
    )
    arguments = parser.parse_args()
    if arguments.out is not None:
        engine, native = commit_data(arguments.out)
        print(
            f"{engine} measurements of the engine benchmark, {native} of the native benchmark"
        )
    write_page()
    print(f"wrote {PAGE.relative_to(ROOT)} and its figures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
