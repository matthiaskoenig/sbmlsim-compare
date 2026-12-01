"""The command line of the native benchmark: `python -m sbmlsim_compare native`.

```bash
# the tasks of a model set: benchmark, complex-models, biomodels
python -m sbmlsim_compare native tasks benchmark --out tasks [--models demo hctz]

# the Python path of every task
python -m sbmlsim_compare native python tasks --out results

# the Rust and the C++ path (native/rust, native/cpp)
native/rust/target/release/sbmlsim-compare-native --out results tasks
native/cpp/build/sbmlsim-compare-cpp --out results tasks

# the equivalence check, which records the agreements into the measurements
python -m sbmlsim_compare native check results --tasks tasks [--paths python rust]
```

The exit code is 0, 1 for a check which fails, a model set without any task
or a task the Python path could not measure, and 2 for a bad command line.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from sbmlsim_compare.native import check as native_check
from sbmlsim_compare.native import python_path, tasks


def _parser() -> argparse.ArgumentParser:
    """Get the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="python -m sbmlsim_compare native",
        description="The native benchmark: one simulation on the Python, Rust and C++ path.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("tasks", help="write the tasks of a model set")
    write.add_argument("corpus", choices=list(tasks.MODEL_SETS))
    write.add_argument("--out", type=Path, required=True)
    write.add_argument("--models", nargs="+", help="the ids of the models, all without")
    run = commands.add_parser("python", help="measure the tasks on the Python path")
    run.add_argument("tasks", type=Path)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--models", nargs="+", help="the ids of the models, all without")
    verify = commands.add_parser("check", help="check that the paths agree")
    verify.add_argument("measurements", type=Path)
    verify.add_argument("--tasks", type=Path, help="the directory of the tasks")
    verify.add_argument(
        "--paths",
        nargs="+",
        choices=list(native_check.PATH_ENGINES),
        default=list(native_check.PATH_ENGINES),
        help="the paths which must have measured every task, all without",
    )
    verify.add_argument("--out", type=Path, help="write the table into a file")
    verify.add_argument("--json", type=Path, help="write the check as JSON")
    verify.add_argument(
        "--no-record",
        action="store_true",
        help="do not write the agreements into the measurements",
    )
    return parser


def main(argv: list[str]) -> int:
    """Run the command line.

    Args:
        argv: the arguments after `native`.

    Returns:
        The exit code.
    """
    arguments = _parser().parse_args(argv)
    if arguments.command == "tasks":
        index = tasks.write_tasks(arguments.corpus, arguments.out, arguments.models)
        for entry in index["tasks"]:
            print(arguments.out / entry["file"])
        for entry in index["skipped"]:
            print(f"no task of {entry['id']}: {entry['message']}")
        return 0 if index["tasks"] else 1
    if arguments.command == "python":
        measured = python_path.run(arguments.tasks, arguments.out, arguments.models)
        for path in measured.written:
            print(path)
        for path, message in measured.failed:
            print(f"{path} not measured: {message}")
        return 1 if measured.failed else 0
    from sbmlsim_compare import measurement

    result = native_check.check(
        measurement.read(arguments.measurements), arguments.paths, arguments.tasks
    )
    if not arguments.no_record:
        native_check.record_agreements(result, arguments.measurements)
    table = native_check.markdown(result)
    print(table, end="")
    if arguments.out:
        arguments.out.write_text(table, encoding="utf-8")
    if arguments.json:
        arguments.json.write_text(native_check.to_json(result) + "\n", encoding="utf-8")
    return 0 if result.passed else 1
